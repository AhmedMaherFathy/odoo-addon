from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class ResourceBooking(models.Model):
    _name = 'resource.booking'
    _description = 'Resource Booking'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'start desc, id desc'

    name = fields.Char(
        string='Reference', required=True, copy=False, readonly=True,
        default='New')
    resource_id = fields.Many2one(
        'resource.booking.resource', string='Resource', required=True,
        tracking=True, index=True, check_company=True)
    resource_type = fields.Selection(related='resource_id.resource_type', store=True)
    user_id = fields.Many2one(
        'res.users', string='Requested by', required=True, tracking=True,
        default=lambda self: self.env.user)
    start = fields.Datetime(required=True, tracking=True, index=True,
                            default=lambda self: fields.Datetime.now())
    stop = fields.Datetime(required=True, tracking=True, index=True,
                           default=lambda self: fields.Datetime.add(fields.Datetime.now(), hours=1))
    purpose = fields.Char(required=True)
    attendee_count = fields.Integer(string='Attendees')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('pending', 'Waiting Approval'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('cancelled', 'Cancelled'),
    ], default='draft', required=True, tracking=True, copy=False, index=True)
    approver_id = fields.Many2one('res.users', string='Approved/Rejected by', readonly=True, copy=False)
    rejection_reason = fields.Text(copy=False)
    can_approve = fields.Boolean(compute='_compute_can_approve')
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    notes = fields.Text()

    _check_dates = models.Constraint(
        'CHECK(stop > start)',
        'The end of the booking must be after its start.')

    # ------------------------------------------------------------------
    # Compute / constraints
    # ------------------------------------------------------------------
    @api.depends_context('uid')
    @api.depends('resource_id.manager_id')
    def _compute_can_approve(self):
        for rec in self:
            rec.can_approve = rec._user_can_approve()

    def _user_can_approve(self):
        self.ensure_one()
        user = self.env.user
        return (user.has_group('resource_booking.group_booking_manager')
                or self.resource_id.manager_id == user)

    @api.constrains('resource_id', 'company_id')
    def _check_company(self):
        for rec in self:
            if rec.resource_id.company_id != rec.company_id:
                raise ValidationError(self.env._(
                    "The resource %(res)s belongs to company %(res_company)s, "
                    "not to the booking company %(company)s.",
                    res=rec.resource_id.display_name,
                    res_company=rec.resource_id.company_id.name,
                    company=rec.company_id.name))

    @api.constrains('attendee_count', 'resource_id')
    def _check_capacity(self):
        for rec in self:
            cap = rec.resource_id.capacity
            if cap and rec.attendee_count > cap:
                raise ValidationError(self.env._(
                    "%(res)s only has capacity for %(cap)s.",
                    res=rec.resource_id.display_name, cap=cap))

    def _conflict_domain(self):
        self.ensure_one()
        return [
            ('id', '!=', self.id),
            ('resource_id', '=', self.resource_id.id),
            ('state', 'in', ('pending', 'approved')),
            ('start', '<', self.stop),
            ('stop', '>', self.start),
        ]

    def _get_conflicts(self):
        self.ensure_one()
        return self.sudo().search(self._conflict_domain())

    @api.constrains('resource_id', 'start', 'stop', 'state')
    def _check_conflicts(self):
        for rec in self:
            if rec.state not in ('pending', 'approved'):
                continue
            conflict = rec._get_conflicts()[:1]
            if conflict:
                raise ValidationError(self.env._(
                    "%(res)s is already booked from %(start)s to %(stop)s (%(ref)s).",
                    res=rec.resource_id.display_name,
                    start=fields.Datetime.to_string(conflict.start),
                    stop=fields.Datetime.to_string(conflict.stop),
                    ref=conflict.name))

    # ------------------------------------------------------------------
    # ORM
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('resource.booking') or 'New'
            if 'company_id' not in vals and vals.get('resource_id'):
                vals['company_id'] = self.env['resource.booking.resource'].browse(
                    vals['resource_id']).company_id.id
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def action_submit(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError(self.env._("Only draft bookings can be submitted."))
            rec.state = 'pending'
            if rec.resource_id.requires_approval:
                rec._notify_approvers()
            else:
                rec.write({'state': 'approved', 'approver_id': self.env.user.id})

    def _notify_approvers(self):
        self.ensure_one()
        approvers = self.resource_id.manager_id
        if not approvers:
            group = self.env.ref('resource_booking.group_booking_manager')
            approvers = group.sudo().user_ids.filtered(
                lambda u: self.company_id in u.company_ids and u.active)
        for user in approvers:
            self.activity_schedule(
                'mail.mail_activity_data_todo',
                user_id=user.id,
                summary=self.env._("Approve booking %s", self.name),
            )

    def action_approve(self):
        for rec in self:
            if not rec._user_can_approve():
                raise AccessError(self.env._("Only a booking manager or the resource approver can approve bookings."))
            if rec.state != 'pending':
                raise UserError(self.env._("Only bookings waiting for approval can be approved."))
            rec.sudo().write({'state': 'approved', 'approver_id': self.env.user.id})
            rec.activity_feedback(['mail.mail_activity_data_todo'])
        return True

    def action_reject(self):
        for rec in self:
            if not rec._user_can_approve():
                raise AccessError(self.env._("Only a booking manager or the resource approver can reject bookings."))
            if rec.state != 'pending':
                raise UserError(self.env._("Only bookings waiting for approval can be rejected."))
            rec.sudo().write({'state': 'rejected', 'approver_id': self.env.user.id})
            rec.activity_feedback(['mail.mail_activity_data_todo'])
        return True

    def action_cancel(self):
        for rec in self:
            if rec.state in ('rejected', 'cancelled'):
                continue
            if rec.user_id != self.env.user and not rec._user_can_approve():
                raise AccessError(self.env._("You can only cancel your own bookings."))
            rec.state = 'cancelled'
            rec.activity_unlink(['mail.mail_activity_data_todo'])
        return True

    def action_reset_draft(self):
        for rec in self:
            if rec.state not in ('rejected', 'cancelled'):
                raise UserError(self.env._("Only rejected or cancelled bookings can be reset to draft."))
            rec.write({'state': 'draft', 'approver_id': False})
        return True

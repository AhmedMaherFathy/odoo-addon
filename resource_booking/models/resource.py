from odoo import fields, models


class ResourceBookingResource(models.Model):
    _name = 'resource.booking.resource'
    _description = 'Bookable Resource'
    _inherit = ['mail.thread']
    _order = 'resource_type, name'

    name = fields.Char(required=True, tracking=True)
    active = fields.Boolean(default=True)
    resource_type = fields.Selection(
        [('room', 'Meeting Room'), ('car', 'Company Car')],
        string='Type', required=True, default='room', tracking=True)
    capacity = fields.Integer(help="Number of seats / people.")
    location = fields.Char(help="Building / floor for rooms.")
    license_plate = fields.Char(help="For cars.")
    requires_approval = fields.Boolean(
        default=True,
        help="If unchecked, bookings are approved automatically on submission.")
    manager_id = fields.Many2one(
        'res.users', string='Approver',
        help="User who can approve bookings of this resource, in addition to booking managers.")
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    booking_ids = fields.One2many('resource.booking', 'resource_id')
    booking_count = fields.Integer(compute='_compute_booking_count')
    notes = fields.Text()

    def _compute_booking_count(self):
        data = self.env['resource.booking']._read_group(
            [('resource_id', 'in', self.ids)], ['resource_id'], ['__count'])
        counts = {res.id: count for res, count in data}
        for rec in self:
            rec.booking_count = counts.get(rec.id, 0)

    def action_view_bookings(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'resource_booking.resource_booking_action')
        action['domain'] = [('resource_id', '=', self.id)]
        action['context'] = {'default_resource_id': self.id}
        return action

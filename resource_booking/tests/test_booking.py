from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestResourceBooking(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env.company
        cls.company_b = cls.env['res.company'].create({'name': 'Company B'})
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        cls.user = Users.create({
            'name': 'Booker', 'login': 'booker',
            'group_ids': [(6, 0, [cls.env.ref('resource_booking.group_booking_user').id])],
            'company_ids': [(6, 0, [cls.company_a.id])], 'company_id': cls.company_a.id,
        })
        cls.other = Users.create({
            'name': 'Other', 'login': 'other',
            'group_ids': [(6, 0, [cls.env.ref('resource_booking.group_booking_user').id])],
            'company_ids': [(6, 0, [cls.company_a.id])], 'company_id': cls.company_a.id,
        })
        cls.manager = Users.create({
            'name': 'Mgr', 'login': 'mgr',
            'group_ids': [(6, 0, [cls.env.ref('resource_booking.group_booking_manager').id])],
            'company_ids': [(6, 0, [cls.company_a.id])], 'company_id': cls.company_a.id,
        })
        Res = cls.env['resource.booking.resource']
        cls.room = Res.create({'name': 'Room A', 'resource_type': 'room', 'capacity': 8,
                               'company_id': cls.company_a.id})
        cls.car = Res.create({'name': 'Car 1', 'resource_type': 'car',
                              'requires_approval': False, 'company_id': cls.company_a.id})
        cls.room_b = Res.create({'name': 'Room B1', 'resource_type': 'room',
                                 'company_id': cls.company_b.id})
        cls.t0 = fields.Datetime.now().replace(microsecond=0)

    def _book(self, resource, start_h, stop_h, user=None, **kw):
        vals = {
            'resource_id': resource.id, 'purpose': 'Test',
            'start': self.t0 + timedelta(hours=start_h),
            'stop': self.t0 + timedelta(hours=stop_h),
            'user_id': (user or self.user).id,
        }
        vals.update(kw)
        return self.env['resource.booking'].with_user(user or self.user).create(vals)

    def test_workflow_and_approval(self):
        b = self._book(self.room, 1, 2)
        self.assertEqual(b.state, 'draft')
        b.action_submit()
        self.assertEqual(b.state, 'pending')
        with self.assertRaises(AccessError):
            b.action_approve()
        b.with_user(self.manager).action_approve()
        self.assertEqual(b.state, 'approved')
        self.assertEqual(b.approver_id, self.manager)

    def test_reject_and_reset(self):
        b = self._book(self.room, 1, 2)
        b.action_submit()
        b.with_user(self.manager).action_reject()
        self.assertEqual(b.state, 'rejected')
        b.action_reset_draft()
        self.assertEqual(b.state, 'draft')

    def test_auto_approval(self):
        b = self._book(self.car, 1, 2)
        b.action_submit()
        self.assertEqual(b.state, 'approved')

    def test_conflict(self):
        b1 = self._book(self.room, 1, 3)
        b1.action_submit()
        b2 = self._book(self.room, 2, 4, user=self.other)
        with self.assertRaises(ValidationError):
            b2.action_submit()
        # back to back is fine
        b3 = self._book(self.room, 3, 4, user=self.other)
        b3.action_submit()
        # cancelled bookings free the slot
        b1.action_cancel()
        with self.assertRaises(ValidationError):
            b2.action_submit()  # still overlaps b3
        b3.action_cancel()
        b2.action_submit()
        self.assertEqual(b2.state, 'pending')

    def test_bad_dates_and_capacity(self):
        with self.assertRaises(Exception):
            self._book(self.room, 2, 1)
        with self.assertRaises(ValidationError):
            self._book(self.room, 1, 2, attendee_count=20)

    def test_company_mismatch(self):
        with self.assertRaises(ValidationError):
            self._book(self.room_b, 1, 2, company_id=self.company_a.id)

    def test_company_from_resource(self):
        b = self.env['resource.booking'].create({
            'resource_id': self.room_b.id, 'purpose': 'x',
            'start': self.t0, 'stop': self.t0 + timedelta(hours=1)})
        self.assertEqual(b.company_id, self.company_b)

    def test_multicompany_rules(self):
        self._book(self.room, 1, 2)
        bb = self.env['resource.booking'].create({
            'resource_id': self.room_b.id, 'purpose': 'x',
            'start': self.t0, 'stop': self.t0 + timedelta(hours=1)})
        visible = self.env['resource.booking'].with_user(self.user).search([])
        self.assertNotIn(bb, visible)
        self.assertEqual(self.env['resource.booking.resource'].with_user(self.user).search(
            [('id', '=', self.room_b.id)]), self.env['resource.booking.resource'])
        with self.assertRaises(AccessError):
            bb.with_user(self.user).read(['name'])

    def test_users_cannot_edit_others(self):
        b = self._book(self.room, 1, 2)
        with self.assertRaises(AccessError):
            b.with_user(self.other).write({'purpose': 'hack'})
        # but others can see it (needed to avoid conflicts)
        self.assertEqual(b.with_user(self.other).purpose, 'Test')

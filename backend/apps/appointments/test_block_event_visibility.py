"""Block visibility on the live Diary channel (final pre-production audit, 2026-12-09).

The block list shows a block to everyone who may open its branch's Diary when its visibility is ALL, only to the
selected users when SELECTED, only to the creator when SELF, and always to the creator. Live BLOCK_CREATED and
BLOCK_UPDATED events now follow the same rule; a user who may no longer see an updated block gets BLOCK_DELETED with
the id only. Real sockets and API writes on the synthetic S3-F fixture (see test_s3f_live_update_branches).
"""
from django.test import SimpleTestCase

from apps.appointments.calendar_events import block_event_for_user
from apps.appointments.test_s3f_live_update_branches import CAL, EXPECTED, DAY, LiveUpdateBranchBase

BLOCKS = '/api/block-appointments/'


class BlockEventForUserTests(SimpleTestCase):

    def payload(self, visibility, created_by=1, selected=()):
        return {'id': 5, 'clinic': 3, 'event_name': 'Private', 'notes': 'n', 'visibility_type': visibility,
                'created_by': created_by, 'visible_to_user_ids': list(selected)}

    def test_all_is_forwarded_to_everyone(self):
        data = self.payload('ALL')
        for event in ('BLOCK_CREATED', 'BLOCK_UPDATED'):
            self.assertEqual(block_event_for_user(event, data, 99), (event, data))

    def test_selected_reaches_selected_users_and_creator_only(self):
        data = self.payload('SELECTED', created_by=1, selected=[2])
        self.assertEqual(block_event_for_user('BLOCK_CREATED', data, 2), ('BLOCK_CREATED', data))
        self.assertEqual(block_event_for_user('BLOCK_CREATED', data, 1), ('BLOCK_CREATED', data))
        self.assertIsNone(block_event_for_user('BLOCK_CREATED', data, 3))
        self.assertEqual(block_event_for_user('BLOCK_UPDATED', data, 3), ('BLOCK_DELETED', {'id': 5, 'clinic': 3}))

    def test_self_reaches_the_creator_only(self):
        data = self.payload('SELF', created_by=1)
        self.assertEqual(block_event_for_user('BLOCK_UPDATED', data, 1), ('BLOCK_UPDATED', data))
        self.assertIsNone(block_event_for_user('BLOCK_CREATED', data, 2))
        self.assertEqual(block_event_for_user('BLOCK_UPDATED', data, 2), ('BLOCK_DELETED', {'id': 5, 'clinic': 3}))

    def test_unknown_or_missing_visibility_fails_closed(self):
        for vis in (None, 'OTHER'):
            data = self.payload(vis, created_by=1)
            self.assertIsNone(block_event_for_user('BLOCK_CREATED', data, 2))
        self.assertIsNone(block_event_for_user('BLOCK_CREATED', self.payload('SELF'), None))

    def test_other_events_are_unchanged(self):
        data = {'id': 5, 'clinic': 3}
        for event in ('BLOCK_DELETED', 'APPOINTMENT_CREATED', 'APPOINTMENT_UPDATED', 'NOTE_CREATED', 'PATIENT_CREATED'):
            self.assertEqual(block_event_for_user(event, data, 2), (event, data))


class BlockEventSocketTests(LiveUpdateBranchBase):
    """B2 listeners: owner_x, frontdesk, bm_view, bm_edit, pract_b2."""

    def block(self, **extra):
        return {'clinic': self.c['B2'].id, 'event_name': 'PRIVSENTINEL', 'notes': 'PRIVSENTINEL notes',
                'date': str(DAY), 'start_time': '09:00:00', 'end_time': '10:00:00', **extra}

    async def test_self_block_reaches_only_its_creator(self):
        socks = await self.open_all(CAL)
        r = await self.call('frontdesk', 'post', BLOCKS, self.block(visibility_type='SELF'))
        self.assertEqual(r.status_code, 201, r.data)
        await self.expect(socks, {'frontdesk': ['BLOCK_CREATED']})
        await self.close_all(socks)

    async def test_selected_block_lifecycle(self):
        socks = await self.open_all(CAL)
        pract = self.u['pract_b2'].id
        r = await self.call('owner_x', 'post', BLOCKS, self.block(visibility_type='SELECTED', visible_to_user_ids=[pract]))
        self.assertEqual(r.status_code, 201, r.data)
        block_id = r.data['id']
        await self.expect(socks, {'owner_x': ['BLOCK_CREATED'], 'pract_b2': ['BLOCK_CREATED']})

        # Made visible to everyone: every B2 listener gets the update (the frontend adds a block it did not have).
        r = await self.call('owner_x', 'patch', f'{BLOCKS}{block_id}/', {'visibility_type': 'ALL'})
        self.assertEqual(r.status_code, 200, r.data)
        await self.expect(socks, self.cal_expect('B2', 'BLOCK_UPDATED'))

        # Made private again: the creator gets the update, everyone else only the id to remove it.
        r = await self.call('owner_x', 'patch', f'{BLOCKS}{block_id}/', {'visibility_type': 'SELF'})
        self.assertEqual(r.status_code, 200, r.data)
        expected = {name: ['BLOCK_DELETED'] for name in EXPECTED['B2']}
        expected['owner_x'] = ['BLOCK_UPDATED']
        frames = await self.expect(socks, expected)
        for name in EXPECTED['B2'] - {'owner_x'}:
            self.assertEqual(frames[name][0]['data'], {'id': block_id, 'clinic': self.c['B2'].id}, name)
            self.assertNotIn('PRIVSENTINEL', str(frames[name][0]))

        # Deleting tells every B2 listener the id, as before.
        r = await self.call('owner_x', 'delete', f'{BLOCKS}{block_id}/')
        self.assertIn(r.status_code, (200, 204))
        await self.expect(socks, self.cal_expect('B2', 'BLOCK_DELETED'))
        await self.close_all(socks)

    async def test_all_block_reaches_every_branch_listener(self):
        socks = await self.open_all(CAL)
        r = await self.call('frontdesk', 'post', BLOCKS, self.block(visibility_type='ALL'))
        self.assertEqual(r.status_code, 201, r.data)
        await self.expect(socks, self.cal_expect('B2', 'BLOCK_CREATED'))
        await self.close_all(socks)

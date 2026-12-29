"""
Client concern 3 (2026-12-24): a user changes their own profile photo straight from the camera icon.

The profile page now sends the photo on its own as soon as it is chosen (``PATCH /api/users/me/``, multipart), instead of
holding it until "Save Changes". That makes the endpoint the thing to trust, so these tests cover what it used to leave
to the browser: only real JPG, PNG or WebP images, at most 5 MB, a random stored name, and a failed save that must not
cost the person the photo they already had.

The page also crops the photo to a square before sending it. The server does not take that on trust: whatever arrives is
stored as a 1080 x 1080 JPEG, centred, turned upright, on white where it was see-through, and with every piece of hidden
data (location, camera, owner, comment, colour profile) removed.

Files are written to a temporary folder with plain file storage, never to the real media folder or to Cloudinary.
Synthetic data only.
"""
import contextlib
import io
import os
import shutil
import tempfile
from unittest import mock

from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.test import TestCase, override_settings
from PIL import ExifTags, Image
from rest_framework.test import APIClient

from apps.accounts import avatar_upload
from apps.accounts.models import User
from apps.clinics.models import Clinic

ME = '/api/users/me/'
PHONE = '+639171234567'
PLAIN_FILE_STORAGE = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}
RED, GREEN, BLUE, WHITE = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)


def image_bytes(image_format='PNG', size=(64, 64), noisy=False):
    """A real picture. `noisy` makes one that does not compress, for the size-limit tests."""
    if noisy:
        picture = Image.frombytes('RGB', size, os.urandom(size[0] * size[1] * 3))
    else:
        picture = Image.new('RGB', size, (20, 150, 140))
    buffer = io.BytesIO()
    picture.save(buffer, image_format)
    return buffer.getvalue()


def photo(name='me.png', image_format='PNG', **kwargs):
    return SimpleUploadedFile(name, image_bytes(image_format, **kwargs), content_type=f'image/{image_format.lower()}')


def upload_of(data, name='me.png', content_type='image/png'):
    return SimpleUploadedFile(name, data, content_type=content_type)


def encoded(picture, image_format='PNG', **save):
    buffer = io.BytesIO()
    picture.save(buffer, image_format, **save)
    return buffer.getvalue()


def bands(size, across=True):
    """A picture of three flat bands (red, green, blue), side by side or one above the other."""
    width, height = size
    picture = Image.new('RGB', size)
    for index, colour in enumerate((RED, GREEN, BLUE)):
        box = ((index * width // 3, 0, (index + 1) * width // 3, height) if across
               else (0, index * height // 3, width, (index + 1) * height // 3))
        picture.paste(colour, box)
    return encoded(picture)


def jpeg_markers(data):
    """The marker byte of every segment before the picture data (0xE1 is EXIF, 0xE2 a colour profile, 0xFE a comment)."""
    assert data[:2] == b'\xff\xd8', 'not a JPEG'
    markers, position = [], 2
    while position < len(data):
        marker = data[position + 1]
        markers.append(marker)
        if marker == 0xDA:  # start of scan: the picture itself follows
            break
        position += 2 + int.from_bytes(data[position + 2:position + 4], 'big')
    return markers


class ProfilePhotoTestBase(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp(prefix='avatar-tests-')
        local_files = override_settings(MEDIA_ROOT=self.media, STORAGES=PLAIN_FILE_STORAGE)
        local_files.enable()
        self.addCleanup(local_files.disable)
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)

        self.clinic = Clinic.objects.create(name='Clinic 1')
        self.user = self.make_user('staff@x.com', 'STAFF')
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def make_user(self, email, role):
        return User.objects.create_user(
            email=email, password='x', first_name=email.split('@')[0].title(), last_name='User',
            clinic=self.clinic, clinic_branch=self.clinic, role=role, phone=PHONE,
        )

    def upload(self, file=None, **extra):
        return self.client.patch(ME, {'avatar': file if file is not None else photo(), **extra}, format='multipart')

    def stored_path(self, name):
        return os.path.join(self.media, name)

    def saved_avatar_name(self):
        self.user.refresh_from_db()
        return self.user.avatar.name if self.user.avatar else None

    def stored_picture(self):
        """The saved photo, read back from disk."""
        picture = Image.open(self.stored_path(self.saved_avatar_name()))
        picture.load()
        return picture

    def stored_bytes(self):
        with open(self.stored_path(self.saved_avatar_name()), 'rb') as saved:
            return saved.read()

    @staticmethod
    def pixel_at(picture, across, down):
        """The colour at a point given as a fraction of the width and height (0.5, 0.5 is the middle)."""
        return picture.getpixel((int(across * picture.width), int(down * picture.height)))

    def assert_colour(self, pixel, expected, tolerance=40):
        """Close to `expected`; a JPEG is never byte-exact."""
        for got, want in zip(pixel, expected):
            self.assertLessEqual(abs(got - want), tolerance, f'{pixel} is not close to {expected}')


class UploadingAPhotoTests(ProfilePhotoTestBase):
    def test_a_photo_sent_on_its_own_is_saved_and_returned(self):
        before = self.user.updated_at
        response = self.upload()
        self.assertEqual(response.status_code, 200, response.data)

        name = self.saved_avatar_name()
        self.assertTrue(name.startswith('avatars/'))
        self.assertTrue(os.path.exists(self.stored_path(name)))
        self.assertTrue(response.data['avatar_url'].endswith(name.removeprefix('avatars/')))
        self.assertIn('/media/avatars/', response.data['avatar_url'])
        self.user.refresh_from_db()
        self.assertGreater(self.user.updated_at, before)

    def test_every_role_can_change_its_own_photo(self):
        for role in ('OWNER', 'BRANCH_MANAGER', 'PRACTITIONER', 'STAFF'):
            with self.subTest(role=role):
                person = self.make_user(f'{role.lower()}-role@x.com', role)
                self.client.force_authenticate(person)
                response = self.upload()
                self.assertEqual(response.status_code, 200, response.data)
                person.refresh_from_db()
                self.assertTrue(person.avatar)

    def test_the_stored_name_is_random_and_always_ends_in_jpg(self):
        # A PNG named like a web page, with a name in the file name: neither may reach the stored file or its URL.
        response = self.upload(SimpleUploadedFile('Maria Santos passport.html', image_bytes('PNG'), content_type='text/html'))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertRegex(self.saved_avatar_name(), r'^avatars/[0-9a-f]{32}\.jpg$')
        self.assertNotIn('Maria', response.data['avatar_url'])
        # Only the cleaned-up photo is stored, never the original upload next to it.
        self.assertEqual(len(os.listdir(os.path.join(self.media, 'avatars'))), 1)

    def test_png_jpeg_and_webp_photos_are_all_accepted(self):
        for image_format in ('PNG', 'JPEG', 'WEBP'):
            with self.subTest(format=image_format):
                response = self.upload(photo(f'me.{image_format.lower()}', image_format))
                self.assertEqual(response.status_code, 200, response.data)
                self.assertTrue(self.saved_avatar_name().endswith('.jpg'))

    def test_replacing_a_photo_removes_the_old_file_after_the_new_one_is_saved(self):
        self.upload(photo('first.png'))
        first = self.saved_avatar_name()
        self.upload(photo('second.png'))
        second = self.saved_avatar_name()

        self.assertNotEqual(first, second)
        self.assertFalse(os.path.exists(self.stored_path(first)))
        self.assertTrue(os.path.exists(self.stored_path(second)))

    def test_the_photo_does_not_change_the_name_or_phone(self):
        self.upload()
        self.user.refresh_from_db()
        self.assertEqual((self.user.first_name, self.user.phone), ('Staff', PHONE))

    def test_the_limits_match_what_the_screen_tells_people(self):
        self.assertEqual(avatar_upload.MAX_AVATAR_BYTES, 5 * 1024 * 1024)
        self.assertEqual(set(avatar_upload.ALLOWED_AVATAR_FORMATS), {'JPEG', 'PNG', 'WEBP'})
        self.assertEqual(avatar_upload.AVATAR_SIDE_PX, 1080)


class StoredAsA1080SquareTests(ProfilePhotoTestBase):
    """The profile screen crops to a square, but the server makes sure of it for every photo it keeps."""

    def test_every_format_and_shape_is_stored_as_a_1080_square_jpeg(self):
        for image_format in ('PNG', 'JPEG', 'WEBP'):
            for size in ((64, 64), (300, 200), (200, 300), (1500, 700)):
                with self.subTest(format=image_format, size=size):
                    response = self.upload(photo(f'me.{image_format.lower()}', image_format, size=size))
                    self.assertEqual(response.status_code, 200, response.data)
                    stored = self.stored_picture()
                    self.assertEqual((stored.format, stored.size, stored.mode), ('JPEG', (1080, 1080), 'RGB'))
                    self.assertTrue(response.data['avatar_url'].endswith('.jpg'))

    def test_a_picture_that_is_already_1080_square_is_still_stored_as_a_jpeg(self):
        self.upload(upload_of(encoded(Image.new('RGB', (1080, 1080), (20, 150, 140)))))
        stored = self.stored_picture()
        self.assertEqual((stored.format, stored.size), ('JPEG', (1080, 1080)))

    def test_a_wide_photo_is_cropped_from_its_centre(self):
        # Red | green | blue: the middle square is all green. The second size is large enough to be reduced.
        for size in ((300, 100), (4500, 1500)):
            with self.subTest(size=size):
                self.upload(upload_of(bands(size, across=True)))
                stored = self.stored_picture()
                for across in (0.1, 0.25, 0.5, 0.75, 0.9):
                    self.assert_colour(self.pixel_at(stored, across, 0.5), GREEN)

    def test_a_tall_photo_is_cropped_from_its_centre(self):
        for size in ((100, 300), (1500, 4500)):
            with self.subTest(size=size):
                self.upload(upload_of(bands(size, across=False)))
                stored = self.stored_picture()
                for down in (0.1, 0.25, 0.5, 0.75, 0.9):
                    self.assert_colour(self.pixel_at(stored, 0.5, down), GREEN)

    def test_a_photo_the_camera_stored_sideways_is_turned_upright(self):
        # Stored 200 x 100 with red on the left and blue on the right, plus the note "turn it 90 degrees clockwise".
        # Turned upright, red is on top and blue below.
        sideways = Image.new('RGB', (200, 100), RED)
        sideways.paste(BLUE, (100, 0, 200, 100))
        note = Image.Exif()
        note[ExifTags.Base.Orientation] = 6

        self.upload(upload_of(encoded(sideways, 'JPEG', exif=note, quality=95), 'me.jpg', 'image/jpeg'))
        stored = self.stored_picture()
        self.assert_colour(self.pixel_at(stored, 0.5, 0.25), RED)
        self.assert_colour(self.pixel_at(stored, 0.5, 0.75), BLUE)

    def test_see_through_areas_become_white_not_black(self):
        picture = Image.new('RGBA', (64, 64), (0, 0, 0, 0))  # fully see-through; the colour hidden underneath is black
        picture.paste((255, 0, 0, 255), (16, 16, 48, 48))

        self.upload(upload_of(encoded(picture)))
        stored = self.stored_picture()
        self.assert_colour(self.pixel_at(stored, 0.05, 0.05), WHITE)
        self.assert_colour(self.pixel_at(stored, 0.5, 0.5), RED)

    def test_a_palette_picture_with_a_see_through_colour_gets_a_white_background(self):
        picture = Image.new('P', (64, 64), 0)
        picture.putpalette([0, 0, 0, 255, 0, 0] + [0] * 762)  # colour 0 is black and see-through, colour 1 is red
        picture.paste(1, (16, 16, 48, 48))

        self.upload(upload_of(encoded(picture, transparency=0)))
        stored = self.stored_picture()
        self.assert_colour(self.pixel_at(stored, 0.05, 0.05), WHITE)
        self.assert_colour(self.pixel_at(stored, 0.5, 0.5), RED)

    def test_a_16_bit_grey_photo_keeps_its_brightness(self):
        # Converted straight to RGB, 30000 of 65535 turns pure white; it should stay a mid grey (about 117 of 255).
        self.upload(upload_of(encoded(Image.new('I;16', (64, 64), 30000))))
        self.assert_colour(self.pixel_at(self.stored_picture(), 0.5, 0.5), (117, 117, 117), tolerance=12)

    def test_grey_black_and_white_and_cmyk_photos_are_accepted(self):
        for mode, image_format in (('L', 'PNG'), ('LA', 'PNG'), ('1', 'PNG'), ('L', 'JPEG'), ('CMYK', 'JPEG')):
            with self.subTest(mode=mode, format=image_format):
                data = encoded(Image.new(mode, (64, 64)), image_format)
                response = self.upload(upload_of(data, f'me.{image_format.lower()}', f'image/{image_format.lower()}'))
                self.assertEqual(response.status_code, 200, response.data)
                stored = self.stored_picture()
                self.assertEqual((stored.format, stored.size, stored.mode), ('JPEG', (1080, 1080), 'RGB'))

    def test_location_camera_owner_comment_and_colour_profile_are_not_kept(self):
        details = Image.Exif()
        details[ExifTags.Base.Make] = 'TestMaker'
        details[ExifTags.Base.Artist] = 'Maria Santos'
        place = details.get_ifd(ExifTags.IFD.GPSInfo)
        place[ExifTags.GPS.GPSLatitudeRef] = 'N'
        place[ExifTags.GPS.GPSLatitude] = (14.0, 35.0, 12.0)
        place[ExifTags.GPS.GPSLongitudeRef] = 'E'
        place[ExifTags.GPS.GPSLongitude] = (120.0, 58.0, 30.0)
        original = encoded(
            Image.new('RGB', (1080, 1080), (20, 150, 140)), 'JPEG',
            exif=details, icc_profile=b'not-a-real-profile' * 20, comment=b'Maria Santos was here',
        )
        # The test only means something if the original really carries them.
        self.assertTrue({0xE1, 0xE2, 0xFE} <= set(jpeg_markers(original)))
        self.assertIn(b'Maria Santos', original)

        self.upload(upload_of(original, 'me.jpg', 'image/jpeg'))
        stored = self.stored_bytes()
        self.assertTrue({0xE1, 0xE2, 0xED, 0xFE}.isdisjoint(jpeg_markers(stored)), jpeg_markers(stored))
        self.assertNotIn(b'Maria', stored)
        self.assertNotIn(b'TestMaker', stored)
        self.assertNotIn(b'Exif', stored)


class RefusedFilesTests(ProfilePhotoTestBase):
    def assert_refused_and_old_photo_kept(self, bad_file, expected_message, during=None):
        """`during` is a patch (not yet started) that is in force only for the refused upload."""
        self.upload(photo('first.png'))
        old = self.saved_avatar_name()

        with during or contextlib.nullcontext():
            response = self.upload(bad_file)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn(expected_message, response.data['avatar'][0])
        self.assertEqual(self.saved_avatar_name(), old)
        self.assertTrue(os.path.exists(self.stored_path(old)))
        self.assertEqual(os.listdir(os.path.join(self.media, 'avatars')), [os.path.basename(old)])

    def test_a_text_file_with_a_picture_name_is_refused(self):
        self.assert_refused_and_old_photo_kept(
            SimpleUploadedFile('me.png', b'just some text', content_type='image/png'), 'not a valid image')

    def test_a_web_page_named_like_a_photo_is_refused(self):
        page = b'<html><script>alert(1)</script></html>'
        self.assert_refused_and_old_photo_kept(SimpleUploadedFile('me.jpg', page, content_type='image/jpeg'), 'not a valid image')

    def test_an_empty_file_is_refused(self):
        self.assert_refused_and_old_photo_kept(SimpleUploadedFile('me.png', b'', content_type='image/png'), 'not a valid image')

    def test_a_cut_off_picture_is_refused(self):
        whole = image_bytes('PNG', size=(120, 120), noisy=True)
        self.assert_refused_and_old_photo_kept(
            SimpleUploadedFile('me.png', whole[: len(whole) // 2], content_type='image/png'), 'not a valid image')

    def test_a_gif_is_refused_with_the_formats_message(self):
        self.assert_refused_and_old_photo_kept(photo('me.gif', 'GIF'), 'Only JPG, PNG or WebP')

    def test_a_cut_off_jpeg_is_refused(self):
        # A JPEG passes Pillow's quick structure check even when its end is missing; it fails when the picture is read.
        whole = image_bytes('JPEG', size=(200, 200), noisy=True)
        self.assert_refused_and_old_photo_kept(
            upload_of(whole[: len(whole) // 2], 'me.jpg', 'image/jpeg'), 'not a valid image')

    def test_a_file_over_the_size_limit_is_refused(self):
        self.assert_refused_and_old_photo_kept(
            photo('big.png', size=(80, 80), noisy=True), 'exceeds the 5 MB limit',
            during=mock.patch.object(avatar_upload, 'MAX_AVATAR_BYTES', 2000))

    def test_a_picture_with_too_many_pixels_is_refused(self):
        self.assert_refused_and_old_photo_kept(
            photo('wide.png', size=(64, 64)), 'too large',
            during=mock.patch.object(avatar_upload, 'MAX_AVATAR_PIXELS', 1000))

    def test_a_picture_far_beyond_what_pillow_will_open_is_refused_as_too_large(self):
        # Pillow refuses to open a picture of more than twice its own limit; that is a "too large", not a "damaged" file.
        self.assert_refused_and_old_photo_kept(
            photo('huge.png', size=(64, 64)), 'too large', during=mock.patch.object(Image, 'MAX_IMAGE_PIXELS', 100))

    def test_a_refused_file_is_not_logged_by_name(self):
        from apps.common.test_logging_privacy import captured_logs_and_stdout
        with captured_logs_and_stdout() as (messages, out):
            self.upload(SimpleUploadedFile('Maria Santos passport.png', b'not a picture', content_type='image/png'))
        self.assertNotIn('Maria', '\n'.join(messages) + out.getvalue())


class WhenSavingFailsTests(ProfilePhotoTestBase):
    def test_a_failed_save_keeps_the_old_photo_and_does_not_show_the_reason(self):
        self.upload(photo('first.png'))
        old = self.saved_avatar_name()

        # A savepoint, as a request has: Django marks the surrounding transaction for rollback when saving raises.
        with transaction.atomic(), mock.patch.object(
                FileSystemStorage, '_save', side_effect=OSError('disk full at /srv/secret/path')):
            response = self.upload(photo('second.png'))

        self.assertEqual(response.status_code, 500)
        self.assertNotIn('disk full', str(response.data))
        self.assertNotIn('/srv/secret', str(response.data))
        self.assertEqual(self.saved_avatar_name(), old)
        self.assertTrue(os.path.exists(self.stored_path(old)))  # the old file used to be deleted before the new one saved

    def test_a_slow_upload_does_not_overwrite_a_change_made_meanwhile(self):
        # While the file is being stored, an administrator renames the account. Saving every field afterwards would
        # have written the old name back.
        original_save = FileSystemStorage._save

        def administrator_renames_then_store(storage, name, content):
            User.objects.filter(pk=self.user.pk).update(first_name='Renamed by an administrator')
            return original_save(storage, name, content)

        with mock.patch.object(FileSystemStorage, '_save', administrator_renames_then_store):
            response = self.upload()

        self.assertEqual(response.status_code, 200, response.data)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Renamed by an administrator')
        self.assertTrue(self.user.avatar)

    def test_a_leftover_old_file_that_cannot_be_deleted_does_not_fail_the_change(self):
        self.upload(photo('first.png'))
        with mock.patch.object(FileSystemStorage, 'delete', side_effect=OSError('locked')):
            response = self.upload(photo('second.png'))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(self.saved_avatar_name())


class OtherProfileRequestsTests(ProfilePhotoTestBase):
    def test_a_multipart_request_without_a_photo_keeps_the_current_photo(self):
        self.upload()
        kept = self.saved_avatar_name()

        response = self.client.patch(ME, {'first_name': 'Pia', 'last_name': 'Cruz', 'phone': PHONE}, format='multipart')
        self.assertEqual(response.status_code, 200, response.data)
        self.user.refresh_from_db()
        self.assertEqual((self.user.first_name, self.user.last_name), ('Pia', 'Cruz'))
        self.assertEqual(self.saved_avatar_name(), kept)
        self.assertTrue(os.path.exists(self.stored_path(kept)))

    def test_a_name_change_can_travel_with_a_photo(self):
        response = self.upload(first_name='Pia')
        self.assertEqual(response.status_code, 200, response.data)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Pia')
        self.assertTrue(self.user.avatar)

    def test_removing_the_photo_with_json_clears_it_and_deletes_the_file(self):
        self.upload()
        old = self.saved_avatar_name()

        response = self.client.patch(ME, {'remove_avatar': True}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(response.data['avatar_url'])
        self.assertIsNone(self.saved_avatar_name())
        self.assertFalse(os.path.exists(self.stored_path(old)))

    def test_removing_the_photo_with_the_multipart_flag_works_too(self):
        self.upload()
        old = self.saved_avatar_name()

        response = self.client.patch(ME, {'remove_avatar': 'true'}, format='multipart')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(self.saved_avatar_name())
        self.assertFalse(os.path.exists(self.stored_path(old)))

    def test_removing_when_there_is_no_photo_is_harmless(self):
        response = self.client.patch(ME, {'remove_avatar': True}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(response.data['avatar_url'])

    def test_a_new_photo_wins_over_the_remove_flag(self):
        response = self.upload(remove_avatar='true')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(self.saved_avatar_name())

    def test_a_failed_removal_keeps_the_photo(self):
        self.upload()
        old = self.saved_avatar_name()
        with mock.patch.object(User, 'save', side_effect=RuntimeError('database unavailable')):
            response = self.client.patch(ME, {'remove_avatar': True}, format='json')
        self.assertEqual(response.status_code, 500)
        self.assertNotIn('database', str(response.data))
        self.assertEqual(self.saved_avatar_name(), old)
        self.assertTrue(os.path.exists(self.stored_path(old)))

    def test_someone_who_is_not_signed_in_cannot_change_a_photo(self):
        anonymous = APIClient()
        response = anonymous.patch(ME, {'avatar': photo()}, format='multipart')
        self.assertEqual(response.status_code, 401)

    def test_one_person_cannot_change_another_persons_photo(self):
        other = self.make_user('other@x.com', 'STAFF')
        self.upload()
        other.refresh_from_db()
        self.assertFalse(other.avatar)


class StaffEditIsNotASecondWayInTests(ProfilePhotoTestBase):
    """
    `avatar` is also a field of the general user serializer, and the staff edit endpoint (Owner and Branch Manager)
    runs every request through it. No screen sends a photo there, but an API call could, and it would have stored the
    file without the checks above (no size limit, no square 1080 JPEG, no hidden data removed). Photos change only
    through ``/api/users/me/``.
    """

    def setUp(self):
        super().setUp()
        self.owner = self.make_user('owner@x.com', 'OWNER')
        self.colleague = self.make_user('colleague@x.com', 'STAFF')
        self.client.force_authenticate(self.owner)

    def edit_colleague(self, data):
        return self.client.patch(f'/api/users/{self.colleague.id}/', data, format='multipart')

    def test_an_owner_cannot_set_a_colleagues_photo_through_the_staff_edit(self):
        response = self.edit_colleague({'avatar': photo(), 'position': 'Office Manager'})
        self.assertEqual(response.status_code, 200, response.data)

        self.colleague.refresh_from_db()
        self.assertFalse(self.colleague.avatar, 'a photo got in through the staff edit, past the upload checks')
        self.assertEqual(self.colleague.position, 'Office Manager', 'the rest of the edit must still be saved')
        self.assertEqual(os.listdir(self.media), [], 'a file was written')

    def test_a_staff_edit_leaves_the_existing_photo_alone(self):
        self.client.force_authenticate(self.colleague)
        self.client.patch(ME, {'avatar': photo()}, format='multipart')
        self.colleague.refresh_from_db()
        kept = self.colleague.avatar.name
        self.assertTrue(kept)

        self.client.force_authenticate(self.owner)
        response = self.client.patch(f'/api/users/{self.colleague.id}/', {'position': 'Receptionist'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.colleague.refresh_from_db()
        self.assertEqual(self.colleague.avatar.name, kept)
        self.assertTrue(os.path.exists(self.stored_path(kept)))

    def test_the_photo_is_still_returned_for_display(self):
        self.client.force_authenticate(self.colleague)
        self.client.patch(ME, {'avatar': photo()}, format='multipart')
        self.client.force_authenticate(self.owner)
        shown = self.client.get(f'/api/users/{self.colleague.id}/').data
        self.assertTrue(shown['avatar_url'])
        self.assertTrue(shown['avatar'])

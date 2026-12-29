"""
Checks and clean-up for a profile photo sent to ``PATCH /api/users/me/`` (client concern 3, 2026-12-24).

The profile screen already limits a photo to a JPG, PNG or WebP of at most 5 MB, but that is only the browser being
polite. The endpoint used to store whatever arrived: a text file, a web page, a huge file. These checks make the
server the authority, and give the person a plain message instead of a failed save.

Every photo that passes is then re-made as a 1080 x 1080 JPEG. The profile screen already crops to that square before
sending, so for the app this is a safety net; for any other caller it guarantees the same result. Re-making the picture
also drops everything hidden inside the original file: phone photos carry the place they were taken (GPS), the camera
and sometimes a name, and none of that should end up on a public image link.
"""
import logging
import uuid
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

MAX_AVATAR_MB = 5
MAX_AVATAR_BYTES = MAX_AVATAR_MB * 1024 * 1024

# A 5 MB PNG can still unpack to hundreds of megapixels. Every colleague's browser would have to decode that picture
# to show a 36-pixel avatar, so the size in pixels is limited as well.
MAX_AVATAR_PIXELS = 25_000_000

# Every stored profile photo is exactly this many pixels wide and tall.
AVATAR_SIDE_PX = 1080
AVATAR_JPEG_QUALITY = 90

# Pillow's name for the format found inside the file.
ALLOWED_AVATAR_FORMATS = frozenset({'JPEG', 'PNG', 'WEBP'})

NOT_AN_IMAGE = 'That file is not a valid image. Please choose a JPG, PNG or WebP photo.'
TOO_LARGE = 'That image is too large. Please choose a smaller photo (under 25 megapixels).'


class AvatarRejected(Exception):
    """The uploaded file cannot be used as a profile photo. The message is safe to show to the person."""


def checked_avatar_upload(uploaded):
    """
    Return the photo as a 1080 x 1080 JPEG file ready to store, or raise ``AvatarRejected``.

    The kind of file is decided by looking inside it, never by its name or the type the browser reported. The stored
    name is a random one, so the person's own file name (which can hold a name or other personal details) never reaches
    the public image URL, and a picture cannot be saved as ``.html``.
    """
    if uploaded.size > MAX_AVATAR_BYTES:
        raise AvatarRejected(f'Image exceeds the {MAX_AVATAR_MB} MB limit. Please choose a smaller file.')

    try:
        uploaded.seek(0)
        image = Image.open(uploaded)
        image_format = image.format
        width, height = image.size
        image.verify()
    except Image.DecompressionBombError:
        raise AvatarRejected(TOO_LARGE) from None
    except Exception:  # Pillow raises many kinds of error for a damaged or unknown file
        raise AvatarRejected(NOT_AN_IMAGE) from None
    finally:
        uploaded.seek(0)

    if image_format not in ALLOWED_AVATAR_FORMATS:
        raise AvatarRejected('Only JPG, PNG or WebP images are allowed.')
    if width * height > MAX_AVATAR_PIXELS:
        raise AvatarRejected(TOO_LARGE)

    try:
        picture = _as_square_jpeg(uploaded)
    except Exception:
        # verify() cannot see every kind of damage (a cut-off JPEG passes it), so a file can still fail here.
        raise AvatarRejected(NOT_AN_IMAGE) from None

    return ContentFile(picture, name=f'{uuid.uuid4().hex}.jpg')


def _as_square_jpeg(uploaded):
    """The picture re-made as a 1080 x 1080 JPEG: centred, turned upright, on white, without any hidden data."""
    uploaded.seek(0)
    with Image.open(uploaded) as opened:  # verify() leaves the first Image.open() unusable, so open it again
        upright = ImageOps.exif_transpose(opened)  # phones store the picture sideways plus a note to turn it
        square = ImageOps.fit(
            _flattened_rgb(upright), (AVATAR_SIDE_PX, AVATAR_SIDE_PX),
            method=Image.Resampling.LANCZOS, centering=(0.5, 0.5),
        )

    # Nothing from the original travels on: not the EXIF (GPS, camera, owner), the colour profile, nor a comment.
    square.info.clear()
    out = BytesIO()
    square.save(out, 'JPEG', quality=AVATAR_JPEG_QUALITY, optimize=True)
    return out.getvalue()


def _flattened_rgb(image):
    """An RGB copy of ``image``. A JPEG has no see-through areas, so those become white, not black."""
    if image.mode.startswith('I;16'):
        # A 16-bit grey photo turns pure white if it is converted straight to RGB; bring it down to 8 bits first.
        image = image.point(lambda value: value * (1 / 256)).convert('L')

    if image.mode in ('RGBA', 'LA', 'PA') or 'transparency' in image.info:
        rgba = image.convert('RGBA')
        white = Image.new('RGBA', rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(white, rgba).convert('RGB')
    return image.convert('RGB')


def replace_avatar(user, new_avatar=None, remove=False, other_fields=()):
    """
    Save a new profile photo (or clear it), and only then delete the old file.

    The old file used to be deleted first. If the new photo then failed to save (storage down, for example) the person
    was left with a record pointing at a file that no longer existed. Now the old file is removed only after the new
    state is saved. Only the avatar, ``other_fields`` and ``updated_at`` are written: an upload can take seconds, and
    saving the whole user afterwards would overwrite anything an administrator changed on the account in the meantime.
    """
    fields = list(other_fields)
    old_name = user.avatar.name if user.avatar else None

    if new_avatar is not None:
        user.avatar = new_avatar
        fields.append('avatar')
    elif remove:
        user.avatar = None
        fields.append('avatar')

    user.save(update_fields=[*fields, 'updated_at'])

    new_name = user.avatar.name if user.avatar else None
    if old_name and old_name != new_name:
        try:
            user._meta.get_field('avatar').storage.delete(old_name)
        except Exception:
            # The record is already correct; a leftover file is only wasted space.
            logger.warning('Could not delete the previous profile photo file of user %s', user.pk, exc_info=True)

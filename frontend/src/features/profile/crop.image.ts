/**
 * The browser side of cropping a profile photo (client concern 3, 2026-12-24): open the chosen file as a picture, and
 * turn the chosen square into the 1080 x 1080 JPEG that is uploaded. The arithmetic is in crop.helpers.ts.
 */
import { CROP_OUTPUT_PX, photoProblem, sourceSquare, type Crop, type PhotoSize } from './crop.helpers';

const JPEG_QUALITY = 0.92;
const UNREADABLE = 'That file could not be opened as a photo. Please choose a JPG, PNG or WebP image.';
export const PREPARE_FAILED = 'Could not prepare your photo. Please try again or choose a different photo.';

/** An error whose message is meant to be shown to the person as it is. */
export class PhotoError extends Error {}

export type LoadedPhoto = {
  /** A temporary link to the chosen file. Release it with URL.revokeObjectURL when the photo is no longer needed. */
  url: string;
  image: HTMLImageElement;
  size: PhotoSize;
};

/**
 * Open the chosen file as a picture. The size is checked as soon as it is known, before anything is drawn, so a huge
 * picture is turned away without being decoded. Rejects with a PhotoError that is safe to show.
 */
export const loadPhoto = (file: Blob): Promise<LoadedPhoto> =>
  new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const image = new Image();

    image.onload = () => {
      // The browser has already turned a sideways phone photo upright, so these are the sizes the person sees.
      const size = { width: image.naturalWidth, height: image.naturalHeight };
      const problem = photoProblem(size);
      if (problem) {
        URL.revokeObjectURL(url);
        reject(new PhotoError(problem));
        return;
      }
      resolve({ url, image, size });
    };
    image.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new PhotoError(UNREADABLE));
    };
    image.src = url;
  });

/**
 * Draw the chosen square into a 1080 x 1080 picture and return it as a JPEG file. Saving it as a JPEG also removes
 * the hidden data a phone photo carries, such as where it was taken. Anything see-through is put on white.
 */
export const cropToJpeg = async ({ image, size }: LoadedPhoto, crop: Crop): Promise<File> => {
  const canvas = document.createElement('canvas');
  canvas.width = CROP_OUTPUT_PX;
  canvas.height = CROP_OUTPUT_PX;
  try {
    const context = canvas.getContext('2d');
    if (!context) throw new PhotoError(PREPARE_FAILED);

    context.fillStyle = '#ffffff';
    context.fillRect(0, 0, CROP_OUTPUT_PX, CROP_OUTPUT_PX);
    context.imageSmoothingEnabled = true;
    context.imageSmoothingQuality = 'high';
    const { x, y, side } = sourceSquare(size, crop);
    context.drawImage(image, x, y, side, side, 0, 0, CROP_OUTPUT_PX, CROP_OUTPUT_PX);

    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', JPEG_QUALITY));
    if (!blob) throw new PhotoError(PREPARE_FAILED);
    return new File([blob], 'profile-photo.jpg', { type: 'image/jpeg' });
  } finally {
    // Some browsers keep a canvas's memory until it is shrunk.
    canvas.width = 0;
    canvas.height = 0;
  }
};

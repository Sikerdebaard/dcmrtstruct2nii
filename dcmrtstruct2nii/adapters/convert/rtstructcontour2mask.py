import numpy as np
from skimage import draw
import SimpleITK as sitk
from tqdm.auto import tqdm

from dcmrtstruct2nii.exceptions import ContourOutOfBoundsException

import logging


class DcmPatientCoords2Mask():
    def _poly2mask(self, coords_x, coords_y, shape):
        mask = draw.polygon2mask(tuple(reversed(shape)), np.column_stack((coords_y, coords_x)))

        return mask

    def _resolve_slice_index(self, contour_z_mm, fallback_continuous_z, slice_z_positions):
        """Map a contour's physical Z to a slice index.

        When ``slice_z_positions`` (per-DICOM ImagePositionPatient[2]
        array in the order ITK stacked the series) is provided, return
        the index of the nearest cached slice. This is robust against
        non-uniform-Z series where SimpleITK's ``ImageSeriesReader``
        compresses per-slice positions into a single averaged
        ``spacing[2]`` and ``TransformPhysicalPointToIndex`` then rounds
        against that average -- causing contours on the irregular side
        of the gap to land on the wrong slice.

        When ``slice_z_positions`` is None (e.g. IPP tag missing from
        an anonymized series), fall back to rounding the continuous
        index that ``TransformPhysicalPointToContinuousIndex`` already
        produced. This preserves legacy behavior on any input that
        previously worked.
        """
        if slice_z_positions is None:
            return int(round(fallback_continuous_z))
        return int(np.argmin(np.abs(np.asarray(slice_z_positions) - contour_z_mm)))

    def convert(self, rtstruct_contours, dicom_image, mask_background, mask_foreground,
                slice_z_positions=None):
        shape = dicom_image.GetSize()

        mask = sitk.Image(shape, sitk.sitkUInt8)
        mask.CopyInformation(dicom_image)

        np_mask = sitk.GetArrayFromImage(mask)
        np_mask.fill(mask_background)

        for contour in tqdm(rtstruct_contours, unit='contours'):
            if contour['type'].upper().replace('_','').strip() not in ['CLOSEDPLANAR', 'INTERPOLATEDPLANAR', 'CLOSEDPLANARXOR']:
                if 'name' in contour:
                    logging.info(f'Skipping contour {contour["name"]}, unsupported type: {contour["type"]}')
                else:
                    logging.info(f'Skipping unnamed contour, unsupported type: {contour["type"]}')
                continue

            coordinates = contour['points']

            pts = np.zeros([len(coordinates['x']), 3])

            for index in range(0, len(coordinates['x'])):
                # lets convert world coordinates to voxel coordinates
                world_coords = dicom_image.TransformPhysicalPointToContinuousIndex((coordinates['x'][index], coordinates['y'][index], coordinates['z'][index]))
                pts[index, 0] = world_coords[0]
                pts[index, 1] = world_coords[1]
                pts[index, 2] = world_coords[2]

            # Resolve the contour's slice index. For DICOM RT, every point
            # in a CLOSED_PLANAR contour shares the same physical Z by
            # construction, so the first point's Z is the contour's Z.
            contour_z_mm = float(coordinates['z'][0])
            z = self._resolve_slice_index(contour_z_mm, pts[0, 2], slice_z_positions)

            try:
                filled_poly = self._poly2mask(pts[:, 0], pts[:, 1], [shape[0], shape[1]])
                new_mask = np.logical_xor(np_mask[z, :, :], filled_poly)
                np_mask[z, :, :] = np.where(new_mask, mask_foreground, mask_background)
            except IndexError:
                # if this is triggered the contour is out of bounds
                raise ContourOutOfBoundsException()
            except RuntimeError as e:
                # this error is sometimes thrown by SimpleITK if the index goes out of bounds
                if 'index out of bounds' in str(e):
                    raise ContourOutOfBoundsException()
                raise e  # something serious is going on

        mask = sitk.GetImageFromArray(np_mask)  # Avoid redundant calls by moving this here
        return mask

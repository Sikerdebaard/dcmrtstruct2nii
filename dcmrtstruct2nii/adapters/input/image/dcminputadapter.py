import numpy as np
import pydicom
import SimpleITK as sitk

from dcmrtstruct2nii.adapters.input.abstractinputadapter import AbstractInputAdapter
from dcmrtstruct2nii.exceptions import InvalidFileFormatException


class DcmInputAdapter(AbstractInputAdapter):
    def ingest(self, input_dir, series_id=None, return_slice_z_positions=False):
        '''
            Load DICOMs from input_dir to a single 3D image and make sure axial
            direction is on third axis.

            :param input_dir: Input directory where the dicom files are located
            :param series_id: Optional, the Series Instance UID for the image
                dicoms
            :param return_slice_z_positions: When True, also return a numpy
                array of per-slice ImagePositionPatient[2] values in the same
                order ITK used to stack the series. The array is needed by
                the rasterizer to map contour Z's to slice indices on
                non-uniform-Z series, where SimpleITK's ImageSeriesReader
                collapses ``spacing[2]`` to an averaged value and breaks
                ``TransformPhysicalPointToIndex``.
            :return: SimpleITK image. When return_slice_z_positions=True,
                returns ``(image, slice_z_positions)``.
        '''
        dicom_reader = sitk.ImageSeriesReader()

        if series_id is None:
            series_id = ''

        dicom_file_names = dicom_reader.GetGDCMSeriesFileNames(str(input_dir), seriesID=series_id)

        if not dicom_file_names:
            raise InvalidFileFormatException('Directory {} is not a dicom'.format(input_dir))

        dicom_reader.SetFileNames(dicom_file_names)

        dicom_image = dicom_reader.Execute()

        if not return_slice_z_positions:
            return dicom_image

        slice_z_positions = _read_slice_z_positions(dicom_file_names, dicom_image)
        return dicom_image, slice_z_positions


def _read_slice_z_positions(dicom_file_names, dicom_image):
    """Read per-slice ImagePositionPatient[2] in the order ITK stacked them.

    ``GetGDCMSeriesFileNames`` returns files in the order
    ``ImageSeriesReader`` uses to build the volume. Reading each file's
    IPP[2] in that order gives us a per-z-index Z position that we can
    use as ground truth when mapping contour Z's to slice indices --
    bypassing SimpleITK's averaged ``spacing[2]`` for non-uniform-Z
    series.

    Returns None if any file is missing the IPP tag (anonymized series,
    corrupt input) so the rasterizer cleanly falls back to the legacy
    ``round(TransformPhysicalPointToIndex)`` path.
    """
    try:
        zs = []
        for path in dicom_file_names:
            ds = pydicom.dcmread(path, stop_before_pixels=True, specific_tags=['ImagePositionPatient'])
            ipp = getattr(ds, 'ImagePositionPatient', None)
            if ipp is None or len(ipp) < 3:
                return None
            zs.append(float(ipp[2]))
    except Exception:
        return None

    if not zs:
        return None
    return np.asarray(zs, dtype=np.float64)

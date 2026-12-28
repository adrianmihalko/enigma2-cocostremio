"""WebP pictures, for images whose own decoder cannot read them (OpenPLi).

Uses the libwebp package when it is installed. Without it the card shows its title.
"""
import ctypes
import struct
from ctypes import POINTER, Structure, byref, c_char_p, c_int, c_size_t, c_uint32, c_void_p

ABI = 0x0209
BGR = 2
LOSSLESS = 2


# Copies of the structures in webp/decode.h.
class _Features(Structure):
	_fields_ = [(n, c_int) for n in ("width", "height", "has_alpha", "has_animation", "format")] + [("pad", c_uint32 * 5)]


class _Options(Structure):
	_fields_ = [(n, c_int) for n in ("bypass_filtering", "no_fancy_upsampling", "use_cropping", "crop_left", "crop_top",
		"crop_width", "crop_height", "use_scaling", "scaled_width", "scaled_height", "use_threads", "dithering_strength",
		"flip", "alpha_dithering_strength")] + [("pad", c_uint32 * 5)]


class _Planar(Structure):
	_fields_ = [("p", c_void_p * 4), ("strides", c_int * 4), ("sizes", c_size_t * 4)]


class _Packed(Structure):
	_fields_ = [("pixels", c_void_p), ("stride", c_int), ("size", c_size_t)]


class _Union(ctypes.Union):
	_fields_ = [("packed", _Packed), ("planar", _Planar)]


class _Output(Structure):
	_fields_ = [(n, c_int) for n in ("colorspace", "width", "height", "is_external_memory")] + [
		("u", _Union), ("pad", c_uint32 * 4), ("private_memory", c_void_p)]


class _Config(Structure):
	_fields_ = [("input", _Features), ("output", _Output), ("options", _Options)]


_lib = None


def available():
	global _lib
	if _lib is None:
		try:
			_lib = ctypes.CDLL("libwebp.so.7")
			_lib.WebPInitDecoderConfigInternal.argtypes = [POINTER(_Config), c_int]
			_lib.WebPGetFeaturesInternal.argtypes = [c_char_p, c_size_t, POINTER(_Features), c_int]
			_lib.WebPDecode.argtypes = [c_char_p, c_size_t, POINTER(_Config)]
		except (OSError, AttributeError):
			_lib = False
	return bool(_lib)


def look_again():
	"""The library may have been installed just now."""
	global _lib
	_lib = _lib or None


def is_webp(data):
	return data[:4] == b"RIFF" and data[8:12] == b"WEBP"


def crop(width, height, ratio):
	"""Return (left, top, width, height) of the centre part with this width/height ratio.

	A picture of a very different shape is left whole, too much would be lost.
	"""
	new_width, new_height = min(width, int(height * ratio + .5)), min(height, int(width / ratio + .5))
	if new_width * new_height < width * height * .75:
		return 0, 0, width, height
	return (width - new_width) // 2, (height - new_height) // 2, new_width, new_height


def to_bmp(data, card_width, card_height):
	"""Return the picture as BMP, cropped to the shape of its card and not larger than it, or None.

	The library crops, shrinks and writes the lines in BMP order itself, so there is no large copy.
	"""
	if not is_webp(data) or not available():
		return None
	config = _Config()
	if not _lib.WebPInitDecoderConfigInternal(byref(config), ABI) or _lib.WebPGetFeaturesInternal(data, len(data), byref(config.input), ABI):
		return None
	# Only lossless pictures are held in memory in full while decoding.
	if config.input.width * config.input.height > (2100000 if config.input.format == LOSSLESS else 25000000):
		return None
	left, top, width, height = crop(config.input.width, config.input.height, card_width / card_height)
	options = config.options
	options.use_cropping, options.flip = 1, 1
	# The library moves an odd corner to the even one before it.
	options.crop_left, options.crop_top, options.crop_width, options.crop_height = left & ~1, top & ~1, width, height
	scale = min(card_width / width, card_height / height)
	if scale < 1:
		width, height = max(1, int(width * scale + .5)), max(1, int(height * scale + .5))
		if card_width - width < 3 and card_height - height < 3:
			width, height = card_width, card_height  # Only rounding, fill the card.
		options.use_scaling, options.scaled_width, options.scaled_height = 1, width, height
	line = (width * 3 + 3) & ~3
	size = line * height
	bitmap = ctypes.create_string_buffer(54 + size)
	struct.pack_into("<2sIHHIIiiHHIIiiII", bitmap, 0, b"BM", 54 + size, 0, 0, 54, 40, width, height, 1, 24, 0, size, 2835, 2835, 0, 0)
	output = config.output
	output.colorspace, output.is_external_memory = BGR, 1
	output.u.packed.pixels = ctypes.addressof(bitmap) + 54
	output.u.packed.stride, output.u.packed.size = line, size
	if _lib.WebPDecode(data, len(data), byref(config)):
		return None
	return bitmap

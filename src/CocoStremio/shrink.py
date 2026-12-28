"""Helper process that makes large covers small. It reads jobs from its input and ends when idle.

It is a separate process because libjpeg ends the program it runs in when a file is broken.
Each job is one line of JSON [source, target, width, height], the answer is "ok" or "keep".
"""
import ctypes
import json
import os
import select
import sys
from ctypes import POINTER, Structure, byref, c_char_p, c_double, c_int, c_size_t, c_ubyte, c_uint, c_ulong, c_void_p

IDLE = 5
QUALITY = 85
GRAY, YCC, BGR = 1, 3, 8
# Sizes of the structures of libjpeg 6.2, which the library compares with its own.
WIDE = ctypes.sizeof(c_void_p) == 8
READER, WRITER = (632, 520) if WIDE else (464, 376)


class Reader(Structure):
	_fields_ = [(n, c_void_p) for n in ("err", "mem", "progress", "client_data")] + [
		("is_decompressor", c_int), ("global_state", c_int), ("src", c_void_p),
		("image_width", c_uint), ("image_height", c_uint), ("num_components", c_int), ("jpeg_color_space", c_int),
		("out_color_space", c_int), ("scale_num", c_uint), ("scale_denom", c_uint), ("output_gamma", c_double)] + [
		(n, c_int) for n in ("buffered_image", "raw_data_out", "dct_method", "do_fancy_upsampling", "do_block_smoothing",
			"quantize_colors", "dither_mode", "two_pass_quantize", "desired_number_of_colors", "enable_1pass_quant",
			"enable_external_quant", "enable_2pass_quant")] + [
		("output_width", c_uint), ("output_height", c_uint), ("out_color_components", c_int), ("output_components", c_int),
		("rest", c_ubyte * 1000)]


class Writer(Structure):
	_fields_ = [(n, c_void_p) for n in ("err", "mem", "progress", "client_data")] + [
		("is_decompressor", c_int), ("global_state", c_int), ("dest", c_void_p),
		("image_width", c_uint), ("image_height", c_uint), ("input_components", c_int), ("in_color_space", c_int),
		("rest", c_ubyte * 1000)]


def library():
	lib = ctypes.CDLL("libjpeg.so.62")
	lib.jpeg_std_error.restype = c_void_p
	lib.jpeg_read_scanlines.argtypes = lib.jpeg_write_scanlines.argtypes = [c_void_p, c_void_p, c_uint]
	lib.jpeg_CreateDecompress.argtypes = lib.jpeg_CreateCompress.argtypes = [c_void_p, c_int, c_size_t]
	lib.jpeg_mem_src.argtypes = [c_void_p, c_char_p, c_ulong]
	lib.jpeg_mem_dest.argtypes = [c_void_p, POINTER(c_void_p), POINTER(c_ulong)]
	return lib


def read(lib, data, card_width, card_height):
	"""Return (pixels, line, width, height, colours) at the smallest size that still fills the card, or None."""
	errors, info = ctypes.create_string_buffer(1000), Reader()
	info.err = lib.jpeg_std_error(errors)
	lib.jpeg_CreateDecompress(byref(info), 62, READER)
	lib.jpeg_mem_src(byref(info), data, len(data))
	lib.jpeg_read_header(byref(info), 1)
	if info.num_components not in (1, 3):
		return None
	# The decoder can leave out detail in steps of an eighth.
	scale = max(1, -(-8 * card_width // info.image_width), -(-8 * card_height // info.image_height))
	if scale > 4:
		return None
	info.scale_num, info.scale_denom = scale, 8
	# Without a conversion to RGB and back.
	info.out_color_space = GRAY if info.num_components == 1 else YCC
	lib.jpeg_start_decompress(byref(info))
	width, height, line = info.output_width, info.output_height, info.output_width * info.num_components
	pixels = ctypes.create_string_buffer(line * height)
	rows = pointers(pixels, line, height)
	done = 0
	while done < height:
		done += lib.jpeg_read_scanlines(byref(info), ctypes.addressof(rows) + done * ctypes.sizeof(c_void_p), height - done)
	lib.jpeg_destroy_decompress(byref(info))
	return pixels, rows, width, height, info.out_color_space


def pointers(pixels, line, height, start=0, upside_down=False):
	first = ctypes.addressof(pixels) + start
	order = range(height - 1, -1, -1) if upside_down else range(height)
	return (c_void_p * height)(*[first + y * line for y in order])


def write(lib, rows, width, height, colours):
	errors, info = ctypes.create_string_buffer(1000), Writer()
	info.err = lib.jpeg_std_error(errors)
	lib.jpeg_CreateCompress(byref(info), 62, WRITER)
	place, size = c_void_p(), c_ulong()
	lib.jpeg_mem_dest(byref(info), byref(place), byref(size))
	info.image_width, info.image_height = width, height
	info.input_components, info.in_color_space = 1 if colours == GRAY else 3, colours
	lib.jpeg_set_defaults(byref(info))
	lib.jpeg_set_quality(byref(info), QUALITY, 1)
	lib.jpeg_start_compress(byref(info), 1)
	lib.jpeg_write_scanlines(byref(info), rows, height)
	lib.jpeg_finish_compress(byref(info))
	data = ctypes.string_at(place, size.value)
	lib.jpeg_destroy_compress(byref(info))
	ctypes.CDLL(None).free(place)
	return data


def shrink(lib, source, target, card_width, card_height):
	with open(source, "rb") as handle:
		data = handle.read()
	if data[:2] == b"\xff\xd8":
		found = read(lib, data, card_width, card_height)
		if not found:
			return False
		_pixels, rows, width, height, colours = found
	else:
		import webp
		bitmap = webp.to_bmp(data, card_width, card_height)
		if not bitmap:
			return False
		width, height = (int.from_bytes(bitmap[at:at + 4], "little") for at in (18, 22))
		rows, colours = pointers(bitmap, (width * 3 + 3) & ~3, height, 54, True), BGR
	small = write(lib, rows, width, height, colours)
	if len(small) >= len(data):
		return False
	with open(target + ".new", "wb") as handle:
		handle.write(small)
	os.replace(target + ".new", target)
	return True


def main():
	lib = library()
	while select.select([0], [], [], IDLE)[0]:
		job = b""
		while not job.endswith(b"\n"):
			part = os.read(0, 4096)
			if not part:
				return
			job += part
		answer = b"ok\n" if shrink(lib, *json.loads(job)) else b"keep\n"
		os.write(1, answer)


if __name__ == "__main__":
	sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
	main()

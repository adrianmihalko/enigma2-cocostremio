"""Draw a QR code without any library. One fixed size (version 3, level L) for up to 53 characters."""
import struct
import zlib

SIZE, DATA, CHECK, QUIET = 29, 55, 15, 4


def _multiply(a, b):
	result = 0
	while b:
		if b & 1:
			result ^= a
		a = a << 1 ^ (0x11d if a & 128 else 0)
		b >>= 1
	return result


def _check(data):
	"""Reed-Solomon check bytes."""
	generator, root = [1], 1
	for _ in range(CHECK):
		generator = [a ^ _multiply(b, root) for a, b in zip(generator + [0], [0] + generator)]
		root = _multiply(root, 2)
	rest = list(data) + [0] * CHECK
	for i in range(len(data)):
		factor = rest[i]
		for j, value in enumerate(generator):
			rest[i + j] ^= _multiply(value, factor)
	return rest[-CHECK:]


def matrix(value):
	"""Rows of booleans, True is dark."""
	value = value.encode("ascii")
	if len(value) > DATA - 2:
		raise ValueError("Too long for this QR code")
	bits = "0100" + format(len(value), "08b") + "".join(format(b, "08b") for b in value) + "0000"
	data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
	data += [(0xec, 0x11)[i % 2] for i in range(DATA - len(data))]
	stream = "".join(format(b, "08b") for b in data + _check(data)) + "0" * 7

	grid = [[None] * SIZE for _ in range(SIZE)]
	for top, left in ((0, 0), (0, SIZE - 7), (SIZE - 7, 0)):
		for y in range(-1, 8):
			for x in range(-1, 8):
				if 0 <= top + y < SIZE and 0 <= left + x < SIZE:
					ring = max(abs(y - 3), abs(x - 3))
					grid[top + y][left + x] = ring < 4 and ring != 2
	for y in range(20, 25):
		for x in range(20, 25):
			grid[y][x] = max(abs(y - 22), abs(x - 22)) != 1
	for i in range(8, SIZE - 8):
		grid[6][i] = grid[i][6] = i % 2 == 0

	# Level L with mask 0, both copies, and the module that is always dark.
	kind = 1 << 3
	rest = kind << 10
	for shift in range(4, -1, -1):
		if rest >> shift + 10 & 1:
			rest ^= 0x537 << shift
	kind = (kind << 10 | rest) ^ 0x5412
	near = [0, 1, 2, 3, 4, 5, 7, 8]
	for i in range(15):
		dark = bool(kind >> i & 1)
		if i < 8:
			grid[near[i]][8] = grid[8][SIZE - 1 - i] = dark
		else:
			grid[8][7 if i == 8 else 14 - i] = grid[SIZE - 15 + i][8] = dark
	grid[SIZE - 8][8] = True

	position, upwards, column = 0, True, SIZE - 1
	while column > 0:
		if column == 6:
			column -= 1
		for y in (range(SIZE - 1, -1, -1) if upwards else range(SIZE)):
			for x in (column, column - 1):
				if grid[y][x] is None:
					grid[y][x] = (stream[position] == "1") != ((x + y) % 2 == 0)
					position += 1
		upwards, column = not upwards, column - 2
	return grid


def png(value, width):
	"""A square picture of exactly this width, with one bit per point and the required border."""
	module = width // (SIZE + 2 * QUIET)
	before = (width - module * SIZE) // 2
	after = width - before - module * SIZE
	padding = -width % 8

	def row(bits):
		return b"\0" + (int(bits, 2) << padding).to_bytes((width + padding) // 8, "big")
	blank = row("0" * width)
	packer = zlib.compressobj(9)
	data = packer.compress(blank * before)
	for line in matrix(value):
		data += packer.compress(row("0" * before + "".join(("1" if dark else "0") * module for dark in line) + "0" * after) * module)
	data += packer.compress(blank * after) + packer.flush()

	def chunk(kind, content):
		return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))
	# Palette: 0 is light, 1 is dark.
	return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, width, 1, 3, 0, 0, 0))
		+ chunk(b"PLTE", b"\xff\xff\xff\0\0\0") + chunk(b"IDAT", data) + chunk(b"IEND", b""))

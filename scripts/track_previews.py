"""Build the lobby thumbnails from the track selection screen in MENU.BPA."""
import struct


def menu_entries(data):
    offset = 4 + 255 * 17
    for i in range(struct.unpack_from("<I", data)[0]):
        raw, size = struct.unpack_from("<13sI", data, 4 + 17 * i)
        name = bytes((b - 0x75 + 3*j) & 255 for j, b in enumerate(raw.split(b"\0")[0]))
        yield name.decode("ascii").upper(), data[offset:offset+size]
        offset += size


def decode_image(data, expected_size):
    # Death Rally BPK stores little-endian LZW codes and rotates each literal.
    literals = [bytes([(i >> 3) | ((i << 5) & 255)]) for i in range(256)]
    table = literals + [b"", b""]
    previous = b""
    width, bit = 9, 0
    output = bytearray()
    while bit + width <= len(data) * 8:
        pos = bit // 8
        code = (int.from_bytes(data[pos:pos+3], "little") >> (bit % 8)) & ((1 << width) - 1)
        bit += width
        if code == 256:
            break
        if code == 257:
            table = literals + [b"", b""]
            previous, width = b"", 9
            continue
        entry = previous + previous[:1] if code == len(table) else table[code]
        if previous and len(table) < 4096:
            table.append(previous + entry[:1])
            if len(table) == 1 << width and width < 12:
                width += 1
        output.extend(entry)
        previous = entry
    if len(output) != expected_size:
        raise ValueError(f"Unexpected artwork size: {len(output)}")
    return output


def build_previews(runtime, paints):
    assets = dict(menu_entries((runtime / "MENU.BPA").read_bytes()))
    palette = assets["MENU.PAL"]
    colors = [tuple(c * 255 // 63 for c in palette[i:i+3]) for i in range(0, 768, 3)]
    folder = runtime / "previews"
    folder.mkdir(exist_ok=True)
    names = []
    for track in range(1, 10):
        pixels = decode_image(assets[f"TSHAPE{track:02}.BPK"], 360 * 274)
        # Average 3x3 source pixels so thin roads survive the reduction.
        rgb = bytearray()
        for y in range(0, 273, 3):
            for x in range(0, 360, 3):
                block = [colors[pixels[(y + dy)*360 + x + dx]] for dy in range(3) for dx in range(3)]
                rgb.extend(sum(channel) // 9 for channel in zip(*block))
        name = f"previews/TR{track}.ppm"
        (runtime / name).write_bytes(b"P6\n120 91\n255\n" + rgb)
        names.append(name)
    # CARRES contains four palette variants of each 100x52 results-screen car.
    # Its first variant uses entries 64..79 for the painted bodywork.
    cars = decode_image(assets["CARRES.BPK"], 6 * 4 * 100 * 52)
    copper = assets["COPPER.PAL"]
    (folder / "copper.pal").write_bytes(copper)
    names.append("previews/copper.pal")
    for color, (_, index) in enumerate(paints):
        body = copper[index*3:index*3+3]
        lookup = list(colors)
        for shade in range(16):
            if shade < 8:
                channels = [c * (0.1 + 0.9 * shade/8) for c in body]
            else:
                channels = [c + (63-c) * (shade-8)/8 for c in body]
            lookup[64 + shade] = tuple(int(c) * 255 // 63 for c in channels)
        for model in range(6):
            start = model * 4 * 5200
            rgb = bytearray()
            for y in range(39):
                for x in range(75):
                    rgb.extend(lookup[cars[start + (y*4//3)*100 + x*4//3]])
            name = f"previews/car{model}-{color}.ppm"
            (runtime / name).write_bytes(b"P6\n75 39\n255\n" + rgb)
            names.append(name)
    return names

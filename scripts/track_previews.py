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


def car_tiles(runtime, menu):
    showroom = decode_image(menu["CARRES.BPK"], 6 * 4 * 100 * 52)
    tiles = [bytes(showroom[model*4*5200 + (y*4//3)*100 + x*4//3]
                   for y in range(39) for x in range(75)) for model in range(6)]
    # SPECIAL has no showroom image. Put one real 40x40 race sprite in
    # the same menu palette and paint mask as the six results-screen cars.
    engine = dict(menu_entries((runtime / "ENGINE.BPA").read_bytes()))
    sprite = decode_image(engine["SPECIAL.BPK"], 96 * 40 * 40)
    track = dict(menu_entries((runtime / "TR0.BPA").read_bytes()))
    width, height = struct.unpack_from("<II", track["TR0-INF.BIN"])
    palette = decode_image(track["TR0-IMA.BPK"], width*height + 778)[10:778]
    target = menu["MENU.PAL"]
    shades = {0: 0}
    for index in range(1, 25):
        if index >= 15:
            shades[index] = 64 + round((index - 15) * 15 / 9)
        else:
            rgb = palette[3*index:3*index+3]
            shades[index] = min((i for i in range(256) if not 64 <= i < 80),
                                key=lambda i: sum((a-b)**2 for a,b in zip(rgb, target[3*i:3*i+3])))
    tiles.append(bytes(shades[sprite[12*1600 + (y*40//39)*40 + x-18]] if 18 <= x < 58 else 0
                       for y in range(39) for x in range(75)))
    return tiles


def build_previews(runtime, paints):
    assets = dict(menu_entries((runtime / "MENU.BPA").read_bytes()))
    palette = assets["MENU.PAL"]
    colors = [tuple(c * 255 // 63 for c in palette[i:i+3]) for i in range(0, 768, 3)]
    folder = runtime / "previews"
    folder.mkdir(exist_ok=True)
    names = []
    for track, shape in enumerate((*range(1, 10), 19), 1):
        pixels = decode_image(assets[f"TSHAPE{shape:02}.BPK"], 360 * 274)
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
    tiles = car_tiles(runtime, assets)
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
        for model, tile in enumerate(tiles):
            rgb = b"".join(bytes(lookup[index]) for index in tile)
            name = f"previews/car{model}-{color}.ppm"
            (runtime / name).write_bytes(b"P6\n75 39\n255\n" + rgb)
            names.append(name)
    return names

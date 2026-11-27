"""Pack the original menu background, selection corners and type into one GDI bitmap."""
import struct
from shutil import copyfile

from track_previews import decode_image, menu_entries


def build_menu_resource(root):
    folder = root / "build/lobby-art"
    write_menu_art(root / "Client", folder)
    resource = folder / "menu.rc"
    copyfile(root / "Drally-OfWin/DR.ICO", folder / "rally.ico")
    resource.write_text('103 ICON "rally.ico"\n110 BITMAP "menu.bmp"\n113 RCDATA "car-mask.bin"\n', encoding="utf-8")
    return resource


def write_menu_art(runtime, folder):
    folder.mkdir(parents=True, exist_ok=True)
    menu = dict(menu_entries((runtime / "MENU.BPA").read_bytes()))
    portrait_top = 480 + 24 + 3 * 16
    shop_top = portrait_top + 2 * 64
    width, height = 640, shop_top + 4 * 64
    pixels = bytearray(width * height)
    pixels[:640*480] = decode_image(menu["MENUBG5.BPK"], 640*480)

    def place_sprites(name, count, size, columns, top, first=0):
        source = decode_image(menu[name], count * size * size)
        for i in range(count):
            x, y = (first+i) % columns * size, top + (first+i) // columns * size
            for row in range(size):
                offset = (y + row) * width + x
                start = (i * size + row) * size
                pixels[offset:offset+size] = source[start:start+size]

    place_sprites("CHOO2.BPK", 4, 24, 4, 480)
    place_sprites("F-SMA3A.BPK", 96, 16, 32, 504)
    for i in range(20):
        place_sprites(f"FACE{i+1:02}.BPK", 1, 64, 10, portrait_top, i)
    for kind, prefix in enumerate(("ENGI", "TIRE", "ARMOR", "REPAANI")):
        names = [f"{prefix}{n}.BPK" for n in range(1, 5)] if kind < 3 else ["REPAANI.BPK"]
        for level, name in enumerate(names):
            frame = decode_image(menu[name], 96 * 64)
            for row in range(64):
                offset = (shop_top + kind * 64 + row) * width + level * 96
                pixels[offset:offset+96] = frame[row*96:(row+1)*96]
    palette = bytearray()
    raw = menu["MENU.PAL"]
    for i in range(0, 768, 3):
        r, g, b = (v * 255 // 63 for v in raw[i:i+3])
        palette.extend((b, g, r, 0))
    offset = 14 + 40 + len(palette)
    header = struct.pack("<2sIHHI", b"BM", offset + len(pixels), 0, 0, offset)
    dib = struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 8, 0, len(pixels), 0, 0, 256, 0)
    bitmap = folder / "menu.bmp"
    bitmap.write_bytes(header + dib + palette + pixels)
    cars=decode_image(menu["CARRES.BPK"],6*4*100*52)
    mask=bytes(cars[model*4*5200+(y*4//3)*100+x*4//3] for model in range(6) for y in range(39) for x in range(75))
    (folder/"car-mask.bin").write_bytes(mask)

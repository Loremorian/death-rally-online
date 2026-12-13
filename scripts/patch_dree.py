from pathlib import Path
import re

SOURCE = Path(__file__).resolve().parents[1] / "upstream" / "DreeRally"


def replace(filename, old, new, marker, count=1):
    path = SOURCE / filename
    content = path.read_bytes()
    if marker.encode() in content:
        return
    # Preserve original source encoding. Only these ASCII spans are changed.
    old = old.replace("\n", "\r\n").encode() if b"\r\n" in content else old.encode()
    new = new.replace("\n", "\r\n").encode() if b"\r\n" in content else new.encode()
    if content.count(old) != count:
        raise SystemExit(f"Unexpected upstream source: {filename}")
    path.write_bytes(content.replace(old, new))


def patch_vegetation():
    file = "race/3dSystem.c"
    replace(file, '#include "3dSystem.h"', '#include "3dSystem.h"\nvoid drmp_draw_vegetation(int object, int face, int material);',
            "void drmp_draw_vegetation(")
    dispatch = "switch (sce2Texture[v1].polygonColour_4B4B6C[dword_481BE8 * 4])"
    replace(file, dispatch,
            "unsigned char material = (unsigned char)sce2Texture[v1].polygonColour_4B4B6C[dword_481BE8 * 4];\n"
            "                if (material == 0x80 || material == 0x8A)\n"
            "                    drmp_draw_vegetation(v1, dword_481BE8, material);\n"
            "                else " + dispatch, "drmp_draw_vegetation(v1,")
    # The decompiler applied both an object-array offset and a vertex-array byte
    # stride to indices that already refer to the current object and vertex.
    for field in ("dword_4B46BC", "dword_4B484C", "dword_4B49DC"):
        replace(file, field+"[v8 + v49]", field+"[v8 /* local face */]", field+"[v8 /* local face */]")
    for old, new in [("v10 / 2", "v10 / 4"), ("v13", "v13 / 2"), ("v11", "v11 / 2")]:
        start = "v12 = (double)" if old == "v10 / 2" else ("v20 = " if old == "v13" else "v21 = ")
        prefix = start + "sce2Texture[id3dObject].dword_4B4328"
        replace(file, prefix+"["+old+"]", prefix+"["+new+"]", prefix+"["+new+"]")


def patch_scene_layers():
    file = "race/3dSystem.c"
    replace(file, "Sce4Texture sce4Texture[100];",
            "Sce4Texture sce4Texture[100];\nstatic int previousSceneTexture[100];",
            "static int previousSceneTexture")
    old = """                                if (dword_46F220[id3dObject][v11] == -1)
                                    dword_46F220[id3dObject][v11] = v12;
                                else
                                    dword_46F220[id3dObject][v11] = v12;"""
    replace(file, old, "                                previousSceneTexture[v12] = dword_46F220[id3dObject][v11];\n"
                       "                                dword_46F220[id3dObject][v11] = v12;", "previousSceneTexture[v12]")
    replace(file, """                if (dword_4A6AFC != -1)
                {
                    v40 = 11 * dword_4A6AFC;
                    v40 = dword_4A6AFC;""",
            "                for (v40 = dword_4A6AFC; v40 >= 0; v40 = previousSceneTexture[v40])\n                {",
            "v40 = previousSceneTexture[v40]")
    # Multi-layer scenery may extend beyond the padded scanline. Clip both
    # axes in screen coordinates before computing any framebuffer addresses.
    path = SOURCE / file
    code = path.read_bytes()
    function = rb"(int   draw3dTexture_43B2F0\([^\n]+\n\{\r?\n).*?^}"
    body = """    const Sce4Texture *texture = &sce4Texture[textureId];
    const int w = texture->tetureWidth_50A180, h = texture->textureHeight_50A184;
    const unsigned char *pixels = (const unsigned char *)trxSCE5Bpk_4A7A28 + texture->textureOffset_50A188;
    const int left = a1 < leftMenuInRaceWidth_456AA0 ? leftMenuInRaceWidth_456AA0 : a1;
    const int right = a1 + w > 320 ? 320 : a1 + w;
    const int bottom = a2 + h > 200 ? 200 : a2 + h;
    for (int y = a2 < 0 ? 0 : a2; y < bottom; ++y) {
        unsigned char *row = (unsigned char *)dword_464F14 + 96 + 512*y;
        for (int x = left; x < right; ++x) {
            unsigned char colour = pixels[(y-a2)*w + x-a1];
            if (colour) row[x] = colour;
        }
    }
    return 0;
}""".encode("ascii")
    if b"\r\n" in code:
        body = body.replace(b"\n", b"\r\n")
    patched, count = re.subn(function, lambda m: m[1] + body, code, flags=re.S | re.M)
    if count != 1:
        raise SystemExit(f"Unexpected scene texture function: {file}")
    if patched != code:
        path.write_bytes(patched)


def patch_effects():
    sound = "sfx/sound.c"
    replace(sound, '#include "../config.h"', '''#include "../config.h"
void drmp_sfx_open(const void *, int);
void drmp_sfx_close(void);
int drmp_sfx_play(int, unsigned, int, int, int);
int drmp_sfx_stop(int);
int drmp_sfx_adjust(int, int, int);
int drmp_sfx_master(int);''', "void drmp_sfx_open(")
    patches = [
        ("result = sub_43EBD0((unsigned int)channelNumber - 1, a3);",
         "\n\t#else\n        result = drmp_sfx_adjust(channelNumber, a2, a3);", "result = drmp_sfx_adjust"),
        ("result = FMUSIC_UpdateXMNote_43EC40(musicModuleModified_456C24, channelNumber - 1, soundNumber - 1, a5, (a4 << 6 >> 16) + 16);",
         "\n    #else\n        result = drmp_sfx_play(channelNumber, soundNumber, a3, a4, a5);", "result = drmp_sfx_play"),
        ("return ccptr;", "\n    #else\n      return drmp_sfx_stop(a1);", "return drmp_sfx_stop"),
        ("if (mainArgs.configNoSoundEffect) {", "\n        #ifdef _NO_MINIFMOD\n            drmp_sfx_open(soundEffectStream, soundEffectSize);\n        #endif", "drmp_sfx_open(soundEffectStream"),
    ]
    for old, addition, marker in patches:
        replace(sound, old, old + addition, marker)
    replace(sound, "void drmp_sfx_open(const void *, int);",
            "void drmp_sfx_open(const void *, int, const char *);", "int, const char *);")
    replace(sound, "drmp_sfx_open(soundEffectStream, soundEffectSize);",
            "drmp_sfx_open(soundEffectStream, soundEffectSize, soundEffect);", "soundEffectSize, soundEffect);")
    for expression in ("(a1 >> 8) * volumeMask_456A34 >> 8", "volumeMask_456A34 * effectVolume_456A2C >> 8"):
        call = "result = FSOUND_SetVolume(channel_456C10, " + expression + ");"
        alternative = "result = drmp_sfx_master(" + expression + ");"
        replace(sound, call, "#ifdef _NO_MINIFMOD\n    " + alternative + "\n    #else\n    " + call + "\n    #endif", alternative)
    replace(sound, "    FSOUND_Stream_Stop(soundStream);",
            "    #ifdef _NO_MINIFMOD\n    drmp_sfx_close();\n    if (musicModule) FMUSIC_FreeSong(musicModule);\n"
            "    #else\n    FSOUND_Stream_Stop(soundStream);", "if (musicModule) FMUSIC_FreeSong")
    replace(sound, "\tmusicModule = NULL;", "    #endif /* stream backend */\n\tmusicModule = NULL;", "/* stream backend */")
    replace(sound, "    FSOUND_Close();", "    drmp_sfx_close(); /* exit */\n    FSOUND_Close();", "/* exit */")
    replace("dr.c", "int sub_413500();", "int sub_413500();\nint drmp_listener(void);\nvoid drmp_car_horns(int);\n"
            "void drmp_engine_pitch(void);\nvoid drmp_pedestrian_hit(int);", "void drmp_car_horns(int);")
    replace("dr.c", "   sub_413500();//parece como lanzar minas hacia detras", "   /* Horns are decoded after AI and network input. */",
            "Horns are decoded after AI")
    replace("dr.c", "            //v52 = (int)dword_4A7D14;", "            drmp_car_horns(dword_4A7A20);\n            //v52 = (int)dword_4A7D14;",
            "drmp_car_horns(dword_4A7A20)")
    replace("dr.c", "5000 * raceParticipant[indexRaceParticipant].rocket",
            "5000 * (raceParticipant[indexRaceParticipant].engine + 3)", "5000 * (raceParticipant[indexRaceParticipant].engine + 3)")
    path = SOURCE / "dr.c"
    source = path.read_bytes()
    for pattern, replacement in [
        (rb"\bv73 = raceParticipantIngame\[ userRaceOrder_4A9EA8\]\.carVelocity_4A7DB0 /  raceParticipant2.*?//TODO FIX SONIDO  sub_43C1B0\(1u, 0x10000, dword_445034\);", b"drmp_engine_pitch();"),
        (rb"(raceParticipantIngame\[ currentDriverSelectedIndex_503518\]\.dword_4A8054 = 45;\s*)if \( v11 \).*?loadMenuSoundEffect\(3u, v16 % 3 \+ 7, 0, v17, 327680\);", rb"\1drmp_pedestrian_hit(currentDriverSelectedIndex_503518);"),
    ]:
        if re.search(pattern, source, flags=re.S):
            source = re.sub(pattern, replacement, source, count=1, flags=re.S)
        elif replacement.split(b"\\1")[-1] not in source:
            raise SystemExit("Unexpected Dree race audio hook")
    source = source.replace(b"raceParticipant2[userRaceOrder_4A9EA8].carType + 25", b"raceParticipant2[drmp_listener()].carType + 25")
    source = source.replace(b"LOBYTE(raceParticipant2[userRaceOrder_4A9EA8].carType) + 25", b"raceParticipant2[drmp_listener()].carType + 25")
    source = source.replace(b"          stopSoundChannel_43C3E0(1u);", b"          /* Engine stop follows the local listener in drmp_engine_pitch. */")
    path.write_bytes(source)


def replace_section(filename, start, end, new, marker):
    source = (SOURCE / filename).read_text(encoding="latin1")
    if marker in source:
        return
    if source.count(start) != 1:
        raise SystemExit(f"Unexpected Dree section: {start}")
    begin = source.index(start)
    finish = source.index(end, begin + len(start))
    replace(filename, source[begin:finish], new, marker)


def patch_dos_race():
    for name in ("drivers.c", "ui/hallOfFame.c"):
        replace(name, '"MATT MILLER"', '"MATT MILER"', '"MATT MILER"')
        replace(name, '"DARK RIDER"', '"DARK RYDER"', '"DARK RYDER"')
    replace("dr.c", '#include "raceParticipant.h"', '#include "raceParticipant.h"\n#include "dree_contact.h"',
            '#include "dree_contact.h"')
    replace_section("dr.c", "      v74 = 0;\n      if ( raceParticipant2[currentDriverSelectedIndex_503518].spikes",
                    "          v70 = 37 * v75;", """      if (raceParticipant2[v5].spikes)
      {
        if (drmp_spikes_hit(&raceParticipantIngame[v5], &raceParticipantIngame[v75],
                            (const unsigned char *)participantCarBpk_5034FC))
        {
""", "if (drmp_spikes_hit(")
    replace_section("dr.c", "v32 = raceParticipantIngame[currentDriverSelectedIndex_503518].absolutePositionX_4A7DB4 - raceMines[v31].dword_481C00;",
                    "      v36 = 0;", """if (!drmp_mine_hit(&raceParticipantIngame[currentDriverSelectedIndex_503518],
                         &raceMines[v31], (const unsigned char *)participantCarBpk_5034FC))
          goto LABEL_82;
""", "if (!drmp_mine_hit(")
    # Signed look-ahead and signed clipping on both axes (dRally race___4ee9ch).
    replace_section("dr.c", "int recalculateCircuitImageOffset_40D560()\n{", "//----- (0040D6B0)", """int recalculateCircuitImageOffset_40D560()
{
  const RaceParticipantIngame *car = &raceParticipantIngame[userRaceOrder_4A9EA8];
  const double radians = (car->carAngle_4A7DAC + 180.0) * 0.01745329251994444;
  dword_4A6B00 = dword_4A7A3C;
  dword_501264 = dword_464F1C;
  dword_4A7A3C = (int)(sin(radians) * car->carVelocity_4A7DB0 * 16.0);
  dword_464F1C = (int)(cos(radians) * car->carVelocity_4A7DB0 * (32.0/3.0));
  if (dword_4A7A3C != dword_4A6B00 || dword_464F1C != dword_501264)
      dword_4A8AA4 = 5;
  if (dword_4A8AA4 > 0) {
      dword_46ECE8 += (dword_4A7A3C - dword_46ECE8) / dword_4A8AA4;
      dword_503504 += (dword_464F1C - dword_503504) / dword_4A8AA4;
      --dword_4A8AA4;
  }
  int x = dword_46ECE8 + (int)car->absolutePositionX_4A7DB4 - raceEffectiveHalfWidth_445014;
  int y = dword_503504 + (int)car->absolutePositionY_4A7DB8 - raceEffectiveHalfHeight_44501C;
  int maxX = circuitWidth_464F40 - raceEffectiveWidth_445010;
  int maxY = circuitHeight_4A7CF8 - raceEffectiveHeight_445018;
  circuitImageOffsetX_456ABC = x < 0 ? 0 : x > maxX ? maxX : x;
  circuitImageOffsetY_456AC0 = y < 0 ? 0 : y > maxY ? maxY : y;
  return circuitImageOffsetY_456AC0;
}

""", "const double radians = (car->carAngle_4A7DAC")


def patch_race_render():
    replace("dr.c","int deployedMines_464F60;","extern int drmp_unlimited_mines, drmp_unlimited_turbo;\nint deployedMines_464F60;","extern int drmp_unlimited_mines,")
    replace("dr.c","--raceParticipant2[currentDriverSelectedIndex_503518].mines;",
            "if (!drmp_unlimited_mines) --raceParticipant2[currentDriverSelectedIndex_503518].mines;","if (!drmp_unlimited_mines)")
    replace("dr.c","if ( raceParticipant2[v0].turboBar_4A68B4 > 0 && raceParticipant2[v0].damageBar_4A6898 > 0 )",
            "if (!drmp_unlimited_turbo && raceParticipant2[v0].turboBar_4A68B4 > 0 && raceParticipant2[v0].damageBar_4A6898 > 0)","if (!drmp_unlimited_turbo")
    # victortrnka/DreeRally b6b2285: dr.exe truncates x and y independently.
    for target, x, y in ((42, "DC4", "DC8"), (43, "DCC", "DD0"),
                          (44, "DD4", "DD8"), (45, "DDC", "DE0")):
        car = "raceParticipantIngame[currentDriverSelectedIndex_503518]"
        corner = "raceParticipantIngame[v0].dword_4A7"
        source = (SOURCE / "dr.c").read_text(encoding="latin1")
        match = re.search(rf"  v{target} = {re.escape(corner+x)} \+ +{re.escape(car)}\.absolutePositionX_4A7DB4\n"
                          rf"      \+ circuitWidth_464F40 \* \(unsigned __int64\)\([^;]+;", source)
        marker = f"v{target} = (int)({corner+x}"
        if marker not in source:
            if not match:
                raise SystemExit(f"Unexpected Dree wheel probe {target}")
            replace("dr.c", match[0], f"  {marker} + {car}.absolutePositionX_4A7DB4)\n"
                    f"      + circuitWidth_464F40 * (int)({car}.absolutePositionY_4A7DB8 + {corner+y});", marker)

    replace("dr.c", "}while ( v2 < 16);", "}while ( v2 < 32);", "}while ( v2 < 32);")
    replace("dr.c", "mines > 0 && raceFrame_481E14 > 430",
            "mines > 0 && deployedMines_464F60 < 32 && raceFrame_481E14 > 430", "mines > 0 && deployedMines_464F60 < 32")
    replace("dr.c", "//TODO FIXdrawExplosion_40FE20();", "drmp_draw_mine_explosions();", "    drmp_draw_mine_explosions();")
    replace("dr.c", "int drawExplosion_40FE20();", "void drmp_draw_mine_explosions(void);\nvoid drmp_begin_headlights(void);", "void drmp_begin_headlights(void);")
    replace("dr.c", "v44 = (double)raceEffectiveHalfWidth_445014;",
            "drmp_begin_headlights();\n  v44 = (double)raceEffectiveHalfWidth_445014;", "  drmp_begin_headlights();")

    light = "race/lightSystem.c"
    replace(light, '#include <math.h>', '#include <math.h>\nextern int trxLITTab_4A9EE0[257];\n'
            'int drmp_headlight_triangle(unsigned char *, const unsigned char *, int, int, int, int, int, int);',
            'int drmp_headlight_triangle(')
    replace(light, '    v7 = 0;', '    if (a7 == (int)trxLITTab_4A9EE0)\n'
            '        return drmp_headlight_triangle((unsigned char *)dword_464F14, (const unsigned char *)a7,\n'
            '                                       pos1x,pos1y,pos2x,pos2y,pos3x,pos3y);\n    v7 = 0;',
            'return drmp_headlight_triangle(')


def patch_pickups_and_dashboard():
    file = "race/powerup.c"
    item_switch = "switch (powerups[v1].powerUp_ID_501BA8)"
    stats = "raceParticipant2[currentDriverSelectedIndex_503518]"
    fields = ("damageBar_4A6898", "turboBar_4A68B4", "weaponsBar_4A68B0")
    before = ", ".join(f"{stats}.{field}" for field in fields)
    replace(file, item_switch, f"int pickupBefore[] = {{ {before} }};\n                                " + item_switch, "int pickupBefore[]")
    end = "v26 = powerups[v1].powerUp_ID_501BA8;"
    replace(file, end, end + '\n                                diagnosticLog("pickup slot=%d type=%d life=%d/%d turbo=%d/%d ammo=%d/%d", currentDriverSelectedIndex_503518, v26, ' +
            ", ".join(f"pickupBefore[{i}], {stats}.{field}" for i,field in enumerate(fields)) + ");", "pickup slot=%d")
    replace(file, "extern int drmp_pickup_value;", '#include "../diagnostics.h"\nextern int drmp_pickup_value;', '#include "../diagnostics.h"')
    # DOS race___526ach samples the same four opaque car pixels after
    # rounding the car position to track pixels, before subtracting the item.
    for axis in ("X", "Y"):
        position = {"X":"absolutePositionX_4A7DB4","Y":"absolutePositionY_4A7DB8"}[axis]
        item = {"X":"posX_501BA0","Y":"posY_501BA4"}[axis]
        expr = f"raceParticipantIngame[v0].{position} - powerups[v1].{item}"
        replace(file, "= "+expr+";", "= (int)"+expr+";", "(int)"+expr, count=2 if axis=="Y" else 1)
    # Repair feedback also works in quick races where the career cash rate is zero.
    replace(file, "powerups[index].dword_501BB4 > 0 && v0 > 0",
            "powerups[index].dword_501BB4 > 0", "if (powerups[index].dword_501BB4 > 0)")
    for amount in ("v0","10 * v0"):
        draw = f'sprintf(DstBuf, "$%d", {amount});'
        guard = f"if (v0 <= 0) break; /* cash: {amount} */"
        replace(file, draw, guard+"\n                    "+draw, guard)
    # Set up the HUD for the local camera while leaving the simulation's
    # canonical player index alone. Only these two UI sections depend on it.
    for start,end in [('  v8 = 0;\n  participantRaceOrderUserFirst_508D44[0]', '  v14 = (unsigned __int8)raceParticipantIngame[v9]'),
                      ('  extractFromBpa("IBFILES.BPA", textureTemp, "BOARDS.BPK");','\n}\n')]:
        source=(SOURCE/"dr.c").read_text(encoding="latin1")
        driver="hudOrderDriver" if "participantRaceOrder" in start else "hudArtDriver"
        marker=f"const int {driver} = drmp_listener();"
        if marker in source: continue
        first=source.index(start)
        old=source[first:source.index(end,first+len(start))]
        line,rest=old.split("\n",1)
        replace("dr.c",old,line+"\n  "+marker+"\n"+
                rest.replace("userRaceOrder_4A9EA8",driver),marker)


def patch_wide_camera():
    file = "dr.c"
    declaration = "int drmp_draw_race_banner(int image, int slide);"
    for path, anchor in ((file, "int raceSemaphore_414FC0();"), ("race/endFlag.c", '#include "endFlag.h"')):
        replace(path, anchor, anchor + "\n" + declaration, declaration)
    for image, slide in (("(int)genlamBpk", "raceSemaphoreWidth_464F64"),
                         ("(int)((char *)genlamBpk + 4800)", "0"),
                         ("(int)((char *)genlamBpk + 9600)", "v2")):
        offset = "336" if slide == "0" else slide + " + 336"
        original = f"drawInRaceImageToBuffer_43B160({image}, 80, 60, dword_464F14 + {offset})"
        call = f"drmp_draw_race_banner({image}, {slide})"
        replace(file, original, call, call)
    flag = "(int)((char*)genflaBpk + 4800 * ((endRaceFlagFrame_481BE0 + 0x8000) >> 16))"
    replace("race/endFlag.c",
            f"drawInRaceImageToBuffer_43B160(\n        {flag},\n        80,\n        60,\n        dword_464F14 + raceFlagWidth_4B3140 + 336)",
            f"drmp_draw_race_banner(\n        {flag}, raceFlagWidth_4B3140)", f"{flag}, raceFlagWidth_4B3140)")
    replace(file, "void drmp_camera_begin(void);",
            "extern int drmp_view_width;\nvoid drmp_camera_begin(void);", "extern int drmp_view_width;")
    replace(file, """      copyBuffer2Screen(
        (void *)(dword_464F14 + leftMenuInRaceWidth_456AA0 + v84 + 96),
        (char *)circuitMatrixHxW_5034F8 + (circuitImageOffsetX_456ABC + v83 * circuitImageOffsetY_456AC0 + dword_4A7A38),
        (raceEffectiveWidth_445010 >> 2) + 1);""", """      void *track_dest = (void *)(dword_464F14 + leftMenuInRaceWidth_456AA0 + v84 + 96);
      const char *track_src = (char *)circuitMatrixHxW_5034F8 +
          circuitImageOffsetX_456ABC + v83 * circuitImageOffsetY_456AC0 + dword_4A7A38;
      if (drmp_view_width == 320)
          copyBuffer2Screen(track_dest, track_src, (raceEffectiveWidth_445010 >> 2) + 1);
      else
          memcpy(track_dest, track_src, raceEffectiveWidth_445010);""", "void *track_dest =")
    replace(file, "if ( raceEffectiveWidth_445010 == 320 )\n      drawSmall",
            "if ( raceEffectiveWidth_445010 == drmp_view_width )\n      drawSmall", "if ( raceEffectiveWidth_445010 == drmp_view_width )")
    # These limits are used by drawing only. Camera dimensions never enter physics.
    for old, new in (
        ("v20 < 360 && v18", "v20 < drmp_view_width + 40 && v18"),
        ("v36 < 340 )", "v36 < drmp_view_width + 20 )"),
        ("v39 < 328 )", "v39 < drmp_view_width + 8 )"),
        *((f"{x} + {margin} < 320 &&", f"{x} + {margin} < drmp_view_width &&")
          for x, margin in (("v2",8),("v19",8),("v36",8),("x",4),("v8",16),("v4",8))),
    ):
        replace(file, old, new, new, count=2 if old.startswith("v2 + 8") else 1)
    for file, old, new in (
        ("race/powerup.c", "v2 < 320 && v3 >= 0", "v2 < drmp_view_width && v3 >= 0"),
        ("race/pedestrian.c", "posXTemp < circuitImageOffsetX_456ABC + 320",
         "posXTemp < circuitImageOffsetX_456ABC + drmp_view_width"),
        ("race/3dSystem.c", "a1 + w > 320 ? 320 : a1 + w", "a1 + w > drmp_view_width ? drmp_view_width : a1 + w"),
        ("race/lightSystem.c", "if ((signed int)v30 > 512)", "if ((signed int)v30 > (drmp_view_width == 320 ? 512 : drmp_view_width))"),
    ):
        path = SOURCE / file
        if b"extern int drmp_view_width;" not in path.read_bytes():
            eol = b"\r\n" if b"\r\n" in path.read_bytes() else b"\n"
            path.write_bytes(b"extern int drmp_view_width;" + eol + path.read_bytes())
        replace(file, old, new, new)
    for file, condition, old_result, wide_result in (
        ("race/3dSystem.c", "if ((signed int)v27 > 512)", "LODWORD(v27) = 512;", "LODWORD(v27)"),
        ("race/3dSystem.c", "if ((signed int)v23 > 512)", "LODWORD(v23) = 512;", "LODWORD(v23)"),
        ("race/lightSystem.c", "if ((signed int)v30 > (drmp_view_width == 320 ? 512 : drmp_view_width))", "v31 = 512;", "v31"),
        ("race/lightSystem.c", "if ((signed int)v23 > 512)", "v25 = 512;", "v25"),
    ):
        path = SOURCE / file
        source = path.read_text(encoding="latin1")
        marker = f"{wide_result} = drmp_view_width == 320 ? 512 : drmp_view_width;"
        if marker in source:
            continue
        start = source.index(condition)
        stop = source.index(old_result, start) + len(old_result)
        replace(file, source[start:stop],
                source[start:stop].replace("> 512", "> (drmp_view_width == 320 ? 512 : drmp_view_width)")
                                  .replace(old_result, marker), marker)


def patch_pickup_sound():
    file = "race/powerup.c"
    source = (SOURCE / file).read_text(encoding="latin1")
    if "drmp_pickup_sound(v0);" in source:
        return
    start = source.index("char getRacePowerUps_410B90()")
    end = source.index("//----- (004", start)
    old = source[start:end]
    scope = old.index("                        if (v0 == userRaceOrder_4A9EA8)")
    body = old.index("                                v11 = 0;", scope)
    finish = old.index("                                goto LABEL_35;", body) + len("                                goto LABEL_35;")
    rest = old.index("                        goto LABEL_18;", finish) + len("                        goto LABEL_18;")
    body_lines = "\n".join(line[8:] if line.startswith(" "*8) else line
                           for line in old[body:finish].splitlines())
    new = old[:scope] + "                        drmp_pickup_sound(v0);\n" + body_lines + old[rest:]
    new = re.sub(r"^    [^\n]+\bv(?:8|9|10|30|31|32); [^\n]*\n", "", new, flags=re.MULTILINE)
    replace(file, old, "extern void drmp_pickup_sound(int);\n\n" + new, "drmp_pickup_sound(v0);")


def patch_enhanced_graphics():
    replace("dr.c", "void drmp_begin_headlights(void);",
            "void drmp_begin_headlights(void);\nvoid drmp_finish_headlights(void);\nvoid drmp_finish_shadows(void);",
            "void drmp_finish_headlights(void);")
    replace("dr.c", "v27 = raceParticipantIngame[v1].participantBpkOffser_4A7D10;",
            "drmp_finish_headlights();\n  v27 = raceParticipantIngame[v1].participantBpkOffser_4A7D10;",
            "drmp_finish_headlights();")
    replace("dr.c", "void drmp_finish_headlights(void);",
            "void drmp_finish_headlights(void);\nvoid drmp_capture_road(void);", "void drmp_capture_road(void);")
    replace("dr.c", "drmp_finish_headlights();", "drmp_finish_headlights();\n  drmp_capture_road();",
            "drmp_capture_road();")
    replace("dr.c", "      drawShadows_40D7B0();",
            "      drawShadows_40D7B0();\n    drmp_finish_shadows();", "drmp_finish_shadows();")
    replace("race/lightSystem.c", "extern int trxLITTab_4A9EE0[257];",
            "extern int trxLITTab_4A9EE0[257];\nextern int drmp_enhanced_graphics;",
            "extern int drmp_enhanced_graphics;")
    replace("race/lightSystem.c", "    if (a7 == (int)trxLITTab_4A9EE0)",
            "    if (a7 == (int)trxLITTab_4A9EE0 || (drmp_enhanced_graphics && a7 == (int)trxVARJOTab_466F00))",
            "drmp_enhanced_graphics && a7")


def patch_adversary_grid():
    # Dree normally assigns SPECIAL to slot zero in a two-car story race.
    # The common physics tables contain only the six showroom cars.
    replace("dr.c", "v6 = raceParticipant[indexRaceParticipantt].carType + 2 * v5;",
            "int model = raceParticipant[indexRaceParticipantt].carType;\n"
            "      int tableModel = model == 6 ? 5 : model;\n"
            "      v6 = tableModel + 2 * v5;", "int tableModel =")
    replace("dr.c", "arrayv29[raceParticipant[indexRaceParticipantt].carType]",
            "arrayv29[tableModel]", "arrayv29[tableModel]")
    replace("dr.c", "    //  v0 += 148;", """    if (drmp_quickrace_active && model == 6) {
        /* Armed medium-difficulty boss. In the duel, handling and armour
           reference the human opponent (difficulty 3, base engine here). */
        RaceParticipant2 *boss = &raceParticipant2[indexRaceParticipantt];
        boss->efectiveEngine_4A6884 = boss->efectiveEngineBackup_4A6888 = 4.6f;
        boss->efectiveTire_4A688C = 0;
        boss->efectiveArmour_4A689C = arrayv59[6 * 3 + 5] + arrayv35[5 * 3 + 4];
        boss->steeringCapacity_4A6894 = 3.75 / arrayv79[6 * 3 + 1];
        boss->carSize_4A6890 = 10.5f;
        boss->weaponsNumber_4A68DC = 2;
        boss->weaponPosition_4A68E4[0] = 30;
        boss->weaponPosition_4A68E4[1] = -30;
        boss->weaponStrength_4A68F4[0] = boss->weaponStrength_4A68F4[1] = 19;
        boss->weaponFlameType[0] = boss->weaponFlameType[1] = 4;
      }
    //  v0 += 148;""", "RaceParticipant2 *boss")
    replace("dr.c", "raceParticipant2[0].carType == 6 && !isMultiplayerGame",
            "!drmp_quickrace_active && raceParticipant2[0].carType == 6 && !isMultiplayerGame",
            "!drmp_quickrace_active && raceParticipant2[0].carType == 6")
    replace("dr.c", "raceParticipant2[0].carType != 6",
            "(drmp_quickrace_active || raceParticipant2[0].carType != 6)",
            "drmp_quickrace_active || raceParticipant2[0].carType != 6", count=4)
    replace("dr.c", "circuits[raceFilePrefix_45EA50[2]-'1']",
            "raceFilePrefix_45EA50[2]=='0' ? \"Adversary\" : circuits[raceFilePrefix_45EA50[2]-'1']",
            """? "Adversary" : circuits""")
    # No SPECIAL damage gauge exists in IBFILES. Use the last showroom gauge.
    replace("dr.c", "int drmp_dree_frame(void);",
            "int drmp_engine_sample(void);\nint drmp_dree_frame(void);", "int drmp_engine_sample(void);")
    replace("dr.c", "raceParticipant2[drmp_listener()].carType + 25",
            "drmp_engine_sample()", "drmp_engine_sample()", count=4)
    replace("dr.c", 'case DELIVERATOR:\n      extractFromBpa("IBFILES.BPA"',
            'case 6: /* Adversary dashboard */\n    case DELIVERATOR:\n      extractFromBpa("IBFILES.BPA"',
            "/* Adversary dashboard */")


def patch_ultrawide_stride():
    # Keep Dree's original offsets for its HUD and use a separate wider surface for the scene.
    file = "dr.c"
    replace(file, "extern int drmp_view_width;",
            "extern int drmp_view_width;\nextern int drmp_view_stride;\nvoid drmp_draw_large_hud(void);",
            "void drmp_draw_large_hud(void);")
    replace(file, "     drawLeftRaceBar_414220();", "     drmp_draw_large_hud();", "     drmp_draw_large_hud();")
    replace(file, " + v84 + 96);\n      const char *track_src",
            " + (v84 / 512) * drmp_view_stride + 96);\n      const char *track_src",
            "(v84 / 512) * drmp_view_stride")
    replace(file, "          dword_4A7A38 += 512;", "          dword_4A7A38 += drmp_view_stride;",
            "          dword_4A7A38 += drmp_view_stride;")
    for start, end in (
        ("      v4 = v3 << 9;", "//----- (00410050)"),
        ("  v5 = (ypos << 9)", "int   drawInRaceImageToBuffer_43B160(int image, int sizex, int sizey, int buffer)\n{"),
        ("      v37 = v14 << 9;", "// 464F14: using guessed type int dword_464F14;"),
    ):
        path = SOURCE / file
        source = path.read_bytes()
        eol = b"\r\n" if b"\r\n" in source else b"\n"
        begin = source.find(start.encode())
        if begin < 0:
            if start.replace("<< 9", "* drmp_view_stride").encode() not in source:
                raise SystemExit(f"Unexpected sprite blitter in {file}: {start.strip()}")
            continue
        stop = source.index(end.replace("\n", eol.decode()).encode(), begin)
        segment = source[begin:stop]
        segment = re.sub(rb"([A-Za-z0-9_]+) << 9", rb"\1 * drmp_view_stride", segment)
        segment = re.sub(rb"(\bv(?:4|5|6|7|12|23|28|37|40) \+= )512;", rb"\1drmp_view_stride;", segment)
        # Decode legacy offsets into column and row before changing the stride.
        segment = re.sub(rb"(- )(400[5-8]|10164)\b",
                         lambda m: b"+ " + str(-int(m[2]) % 512).encode() + b" - " +
                         str((int(m[2]) + 511) // 512).encode() + b"*drmp_view_stride", segment)
        segment = re.sub(rb"(v(?:5|28|37) [<>]=? )102400", rb"\1(200 * drmp_view_stride)", segment)
        segment = re.sub(rb"((?:v40|v31) > )512(?= \))", rb"\1(drmp_view_width > 512 ? drmp_view_width : 512)", segment)
        segment = re.sub(rb"(LODWORD\((?:v40|v31)\) = )512;", rb"\1drmp_view_width > 512 ? drmp_view_width : 512;", segment)
        path.write_bytes(source[:begin] + segment + source[stop:])
    for old in ("result += 512 - sizex;", "result = 512 - width;", "v5 += 512 - width;"):
        new = old.replace("512", "drmp_view_stride")
        replace(file, old, new, new)
    replace(file, "v5 += 472;", "v5 += drmp_view_stride - 40;", "v5 += drmp_view_stride - 40;")
    for filename in (file, "race/pedestrian.c"):
        replace(filename, "v5 += 496;", "v5 += drmp_view_stride - 16;", "v5 += drmp_view_stride - 16;")
    for filename, offsets in (
        ("race/pedestrian.c", (("(v28 << 9)", 3),)),
        ("race/powerup.c", (("(v3 << 9)", 1),)),
        ("race/3dSystem.c", (("(v11 << 9)", 2), ("512*y", 1))),
        ("race/lightSystem.c", (("v11 << 9", 4),)),
    ):
        path = SOURCE / filename
        content = path.read_bytes()
        if b"extern int drmp_view_stride;" not in content:
            path.write_bytes(b"extern int drmp_view_stride;" +
                             (b"\r\n" if b"\r\n" in content else b"\n") + content)
        for old, count in offsets:
            new = old.replace(" << 9", " * drmp_view_stride").replace("512*y", "drmp_view_stride*y")
            replace(filename, old, new, new, count=count)


def main():
    replace("race/powerup.c","v0 = Val;", "v0 = drmp_pickup_value ? drmp_pickup_value : Val;", "v0 = drmp_pickup_value",count=2)
    replace("race/powerup.c","Powerup powerups[16];","extern int drmp_pickup_value;\nPowerup powerups[16];","extern int drmp_pickup_value;")
    patch_race_render()
    patch_dos_race()
    crossing = "if ( raceParticipantIngame[v11].actualVaiZone_4A7D00 == circuitVaiZones_4A685C )\n    {"
    replace("dr.c", crossing, crossing + "\n      extern void drmp_lap_crossed(int, int);\n"
            "      if (!raceParticipantIngame[v11].hasFinishedTheRace_4A7E0C) drmp_lap_crossed(v11, raceFrame_481E14);",
            "drmp_lap_crossed(v11,")
    patch_effects()
    patch_pickups_and_dashboard()
    replace("dr.c", "  SDL_UpdateRect(screenSurfaceTemp, 0, 0, screenSurfaceTemp->w, screenSurfaceTemp->h);",
            "  extern int drmp_present_software(SDL_Surface *);\n  if (!drmp_present_software(screenSurfaceTemp))\n"
            "    SDL_UpdateRect(screenSurfaceTemp, 0, 0, screenSurfaceTemp->w, screenSurfaceTemp->h);",
            "if (!drmp_present_software")
    replace("dr.c", "          if ( *(_DWORD *)screenSurface >= 0 )",
            "          extern int drmp_toggle_window(void);\n          if (drmp_toggle_window()) continue;\n"
            "          if ( *(_DWORD *)screenSurface >= 0 )", "if (drmp_toggle_window())")
    replace("dr.c", "  HMODULE ddrawModule;\n  diagnosticInit();",
            '  HMODULE ddrawModule;\n  extern int drmp_menu_music(void);\n'
            '  if (__argc == 2 && !strcmp(__argv[1], "--menu-music")) return drmp_menu_music();\n'
            '  diagnosticInit();', "return drmp_menu_music();")
    # Keep the cooldown indexed by driver, and the explosion indexed by mine
    # even when different clients see different parts of the track.
    replace("dr.c", "ticksToWaitDropMine_4A7EA8[v1 / 4] =", "ticksToWaitDropMine_4A7EA8[v0] =",
            "ticksToWaitDropMine_4A7EA8[v0] = 50", count=2)
    replace("dr.c", "v2 = 0;//raceMines[v2].dword_481C00;", "v2 = v21; /* current mine */", "/* current mine */")
    replace("dr.c", "raceMines[v18].dword_481C00 = v8 + 4;",
            "raceMines[v18].unk_481C08 = -1;\n          raceMines[v18].unk_481C0C = 0;\n"
            "          raceMines[v18].dword_481C00 = v8 + 4;", "raceMines[v18].unk_481C08 = -1;")
    path = SOURCE / "dr.c"
    source = path.read_bytes()
    move = b"memmove(&raceMines[v2], &raceMines[v2+1], (v13-v1) * sizeof(raceMines[0]));"
    if move not in source:
        start = source.index(b"v16 = v2;// raceMines")
        end = source.index(b"while ( v17 );", start) + len(b"while ( v17 );")
        path.write_bytes(source[:start] + move + source[end:])
    replace("dr.c", "int loadCircuitDatFiles();", "float drmp_steering_factor(int, unsigned char);\nint loadCircuitDatFiles();",
            "float drmp_steering_factor(int, unsigned char);")
    replace("dr.c", "&trxDRVDat_501280[400], 0x400u", "&trxDRVDat_501280[drmp_quickrace_active ? 256 : 400], sizeof(drvdat_4796A0)",
            "drmp_quickrace_active ? 256 : 400")
    replace("dr.c", "drvdat_4796A0[v32] *", "drmp_steering_factor(v38, v32) *", "drmp_steering_factor(v38, v32)")
    replace("dr.c", "drvdat_4796A0[v2] *", "drmp_steering_factor(v0, v2) *", "drmp_steering_factor(v0, v2)", count=2)
    replace("dr.c", "  setRaceWindowCaption();//cambiar el caption",
            '  setRaceWindowCaption();//cambiar el caption\n  if (drmp_quickrace_active) {\n'
            '    extern char *circuits[];\n    char caption[80];\n'
            '    snprintf(caption, sizeof(caption), "DreeRally - %s", circuits[raceFilePrefix_45EA50[2]-\'1\']);\n'
            '    SDL_WM_SetCaption(caption, NULL);\n  }', "SDL_WM_SetCaption(caption, NULL)")
    patch_vegetation()
    patch_scene_layers()
    replace("dr.c", '      if ( isDemo_456B10 )\n        racePauseMenu_4064A0(1);\n      else\n        racePauseMenu_4064A0(0);\n      dword_464F68 = 1;',
            '      if ( isDemo_456B10 || drmp_quickrace_active )\n        racePauseMenu_4064A0(1);\n      else\n        racePauseMenu_4064A0(0);\n      dword_464F68 = 1;',
            'isDemo_456B10 || drmp_quickrace_active')
    hooks = [
        ("void sub_4138A0();", "extern int drmp_humans;\nvoid drmp_input(int);\nvoid drmp_camera_begin(void);\nvoid drmp_camera_end(void);\nvoid sub_4138A0();", "void drmp_camera_begin(void);"),
        ("        v51 = 0;", "        drmp_input(dword_4A7A20);\n        v51 = 0;", "drmp_input(dword_4A7A20)"),
        ("if ( dword_464F6C || v51 != userRaceOrder_4A9EA8 && !isMultiplayerGame )",
         "if ( drmp_humans ? v51 >= drmp_humans : (dword_464F6C || (v51 != userRaceOrder_4A9EA8 && !isMultiplayerGame)) )", "v51 >= drmp_humans"),
        ("if ( (v1 != result || dword_464F6C) &&", "if ( (drmp_humans ? v1 >= drmp_humans : (v1 != result || dword_464F6C)) &&", "v1 >= drmp_humans"),
        ("v14 = indexRaceParticipantt == userRaceOrder_4A9EA8;", "v14 = drmp_humans ? indexRaceParticipantt < drmp_humans : indexRaceParticipantt == userRaceOrder_4A9EA8;", "indexRaceParticipantt < drmp_humans"),
        ("if ( !v74 && (raceParticipantIngame", "if ( !drmp_humans && !v74 && (raceParticipantIngame", "!drmp_humans && !v74"),
        ("    recalculateCircuitImageOffset_40D560();", "    drmp_camera_begin();\n    recalculateCircuitImageOffset_40D560();", "    drmp_camera_begin();"),
    ]
    for old, new, marker in hooks:
        replace("dr.c", old, new, marker)
    # A local spectator still uses the shared clock, but no driver reads input.
    replace("dr.c", "extern int drmp_humans;", "extern int drmp_humans;\nextern int drmp_demo;", "extern int drmp_demo;")
    for test in ("v51 >= drmp_humans", "v1 >= drmp_humans", "indexRaceParticipantt < drmp_humans"):
        guard = "!drmp_demo && " if "<" in test else "drmp_demo || "
        replace("dr.c", "drmp_humans ? " + test, "drmp_humans ? (" + guard + test + ")", guard + test)
    # FMOD plays in the engine process, while the focused LAN window belongs to Tk.
    replace("dr.c", "FSOUND_Init(44100, 64, 0)",
            'FSOUND_Init(44100, 64, getenv("DRMP_MAPPING") ? FSOUND_INIT_GLOBALFOCUS : 0)',
            "FSOUND_INIT_GLOBALFOCUS")
    replace("dr.c", "  musicPlayMusic();\n  //setMusicVolume(0);",
            "  if (!drmp_humans) musicPlayMusic();\n  //setMusicVolume(0);",
            "if (!drmp_humans) musicPlayMusic();")
    replace("dr.c", "void drmp_input(int);",
            "void drmp_input(int);\nvoid drmp_next_tick(void);\nextern int drmp_clock;", "extern int drmp_clock;")
    replace("dr.c", "    v45 = dword_4A9EAC;",
            "    drmp_next_tick();\n    v45 = drmp_humans ? 1 : dword_4A9EAC;", "    drmp_next_tick();")
    replace("dr.c", "int refreshScreenWithDelay()\n{", "int refreshScreenWithDelay()\n{\n"
            "  if (drmp_clock) return drmp_clock;", "if (drmp_clock) return drmp_clock;")
    # The private race engine has no visible menu to fade. Apply the full
    # palette transition but don't wait for 126 invisible refresh frames.
    dr = SOURCE / "dr.c"
    raw = dr.read_bytes()
    start = raw.index(b"int refreshPaleteCheat()\r\n{") if b"int refreshPaleteCheat()\r\n{" in raw else raw.index(b"int refreshPaleteCheat()\n{")
    end = raw.index(b"//-----", start)
    fade = raw[start:end]
    wait = b"    waitWithRefresh();"
    fast = b"    if (!drmp_quickrace_active) waitWithRefresh();"
    if fade.count(fast) != 2:
        if fade.count(wait) != 2:
            raise SystemExit("Unexpected Dree race palette transition")
        dr.write_bytes(raw[:start] + fade.replace(wait, fast) + raw[end:])
    replace("dr.c", "  waitTwoSeconsAndExecFunc_43CBB0();", "  if (!drmp_quickrace_active) waitTwoSeconsAndExecFunc_43CBB0();",
            "if (!drmp_quickrace_active) waitTwoSeconsAndExecFunc_43CBB0();")
    replace("dr.c", "  drawToBlackScreen();//esto pone", "  if (!drmp_quickrace_active) drawToBlackScreen();//esto pone",
            "if (!drmp_quickrace_active) drawToBlackScreen();")
    replace("dr.c", "    while ( dword_481BE8 == refreshScreenWithDelay() )",
            "    while ( !drmp_humans && dword_481BE8 == refreshScreenWithDelay() )",
            "!drmp_humans && dword_481BE8 ==")
    solo_finish = "    if ( framesAfterEndRaceOrCrash_4AA508 > 300 )"
    old_capture = ("    drmp_camera_end();\n"
                   "    if (drmp_humans && framesAfterEndRaceOrCrash_4AA508 > 300) break;\n")
    old_finish = old_capture + solo_finish
    finish_source = old_finish if old_finish in path.read_text(encoding="latin1") else solo_finish
    new_finish = "    if (!drmp_humans && framesAfterEndRaceOrCrash_4AA508 > 300)"
    replace("dr.c", finish_source, new_finish, new_finish)
    # Keep the local camera selected through the original mushroom filter.
    before_timers = "    v90 = dword_4A9EA4;"
    replace("dr.c", before_timers, "    drmp_camera_end();\n"
            "    if (drmp_humans && framesAfterEndRaceOrCrash_4AA508 > 300) break;\n"+before_timers,
            "    drmp_camera_end();")
    replace("race/powerup.c", "if (v20 == userRaceOrder_4A9EA8)",
            "if (v20 == drmp_listener())", "if (v20 == drmp_listener())")
    replace("race/powerup.c", "void powerUpTaken_410050()", "extern int drmp_listener(void);\n\nvoid powerUpTaken_410050()",
            "extern int drmp_listener(void);")
    replace("dr.c", "  while ( !dword_464F68 );",
            "  while ( !dword_464F68 && !drmp_dree_frame() );", "&& !drmp_dree_frame()")
    replace("dr.c", "  while ( !dword_464F68 && !drmp_dree_frame() );",
            "  while ( !dword_464F68 && !drmp_dree_frame() );\n  drmp_clock = 0;", "  drmp_clock = 0;")
    replace("sfx/minifmod/fmod.h",
            "#if (!defined(WIN32) && !defined(_WIN32) && !defined(__WIN32__) && !defined(_WIN64) && !defined(_WIN32_WCE) && !defined(_XBOX)) || (defined(__GNUC__) && defined(WIN32))\n#ifndef PORTABILITY\n\t#ifndef  \n        #define  \n    #endif\n#endif",
            "#if !defined(_WIN32)", "#if !defined(_WIN32)")
    replace("dr.c", "    glMatrixMode(GL_PROJECTION);\n    glLoadIdentity();\n    glMatrixMode(GL_PROJECTION);",
            "    if (!screenSurface) {\n"
            "      diagnosticLog(\"OpenGL unavailable (%s), using SDL software video\", SDL_GetError());\n"
            "      mainArgs.configGL = 0;\n"
            "      SetVideoMode(fullScreen);\n"
            "      return;\n"
            "    }\n    glMatrixMode(GL_PROJECTION);\n    glLoadIdentity();\n    glMatrixMode(GL_PROJECTION);",
            "OpenGL unavailable")
    replace("dr.c", "screenSurface = SDL_SetVideoMode(640, 480, 32, flagsNoGL);",
            "screenSurface = SDL_SetVideoMode(640, 480, 32, flagsNoGL);\n"
            "    if (!screenSurface) { diagnosticLog(\"SDL video failed: %s\", SDL_GetError()); exit(1); }",
            "SDL video failed")
    replace("ui/menu.c", "  checkAndOpenAnimation();",
            "  /* DRMP bypasses career menus for a standalone race. */\n"
            "  { extern int drmp_dree_quickrace(void);\n"
            "    screenBuffer = v1;\n"
            "    if (drmp_dree_quickrace()) { free(v1); return 0; }\n"
            "  }\n  checkAndOpenAnimation();", "DRMP bypasses")
    replace("dr.c", 'void   startRace(int a1, int a2);',
            'int drmp_dree_frame(void);\nvoid   startRace(int a1, int a2);', "int drmp_dree_frame(void);")
    replace("dr.c", "int drmp_dree_frame(void);", "extern int drmp_quickrace_active;\nint drmp_dree_frame(void);", "extern int drmp_quickrace_active;")
    patch_wide_camera()
    patch_pickup_sound()
    patch_enhanced_graphics()
    patch_adversary_grid()
    patch_ultrawide_stride()


if __name__ == "__main__":
    main()

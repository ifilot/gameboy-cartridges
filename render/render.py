#!/usr/bin/env python3
"""Render the populated cartridge PCBs with KiCad and Blender.

Steps, for each board:
  1. Copy the board to the work folder, set its real thickness (1.0 mm),
     point its 3D models at the KiCad 10 library, drop the models of the
     footprints that are left empty and flatten the flash to a real TSOP.
  2. Export the board with its component models as GLB, and the copper,
     mask and silkscreen layers as SVG (kicad-cli).
  3. Turn the layers into textures (rsvg-convert, Pillow).
  4. Build the scene and render it in Blender (scene.py).

Tools are found on PATH or through KICAD_CLI and BLENDER. Windows programs
(.exe) work from WSL: their paths are converted with wslpath.

  python3 render/render.py                                  # every board, hero and top view, to img/
  python3 render/render.py --boards atf1502 --views hero --samples 64 --width 800
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
LAYERS = ["F.Cu", "F.Mask", "F.SilkS", "B.Cu", "B.Mask", "B.SilkS"]
PX_PER_MM = 64
THICKNESS_MM = 1.0  # the boards are made 1.0 mm thick (the Fab note), the files say 1.6

# KiCad's TSOP-I-32 model is 1.7 mm tall with a 1.5 mm body; the SST39SF0x0
# is 1.0 mm. Its height is scaled by this factor, leads and all.
TSOP_HEIGHT = 0.6

# Per board: the KiCad file, the footprints left empty, and the flash chip.
BOARDS = {
    "sst39sf010": dict(
        pcb=REPO / "gb-cart-sst39sf010" / "gb-cart-sst39sf010.kicad_pcb",
        empty=["U1"],  # the PLCC32 alternative to the TSOP32 U3
        flash="U3",
    ),
    "atf1502": dict(
        pcb=REPO / "gb-cart-atf1502" / "pcb" / "gb-cart.kicad_pcb",
        empty=["J1"],  # the JTAG header, only fitted to program the CPLD
        flash="U3",
    ),
}

WINDOWS_TOOLS = {  # preferred on WSL: these reach the GPU through OptiX
    "KICAD_CLI": "/mnt/c/Program Files/KiCad/*/bin/kicad-cli.exe",
    "BLENDER": "/mnt/c/Program Files/Blender Foundation/Blender*/blender.exe",
}


def tool(env, *names):
    if os.environ.get(env):
        return os.environ[env]
    found = sorted(Path("/").glob(WINDOWS_TOOLS[env].lstrip("/")))
    if found:
        return str(found[-1])
    for name in names:
        if shutil.which(name):
            return shutil.which(name)
    sys.exit(f"{env}: tool not found; set {env}")


def native(exe, path):
    """Path as the program exe expects it (Windows path for an .exe on WSL)."""
    if exe.lower().endswith(".exe") and shutil.which("wslpath"):
        return subprocess.check_output(["wslpath", "-w", str(path)], text=True).strip()
    return str(path)


def run(cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def sexpr_end(text, start):
    """Index just past the s-expression that opens at text[start]."""
    depth = 0
    in_str = False
    i = start
    while True:
        c = text[i]
        if in_str:
            if c == "\\":
                i += 1
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1


def footprint_ref(block):
    m = re.search(r'\(property "Reference" "([^"]+)"', block) or re.search(r'\(fp_text reference "([^"]+)"', block)
    return m.group(1) if m else None


def patch_board(src, dst, empty, flash):
    text = src.read_text(encoding="utf-8")
    text = re.sub(r"(\(general\s*\(thickness )[\d.]+", rf"\g<1>{THICKNESS_MM}", text, count=1)
    # Older boards name the models through retired variables, as VRML.
    text = re.sub(r"\$\{(KISYS3DMOD|KICAD\d*_3DMODEL_DIR)\}", "${KICAD10_3DMODEL_DIR}", text)
    text = re.sub(r'(\(model "[^"]+)\.wrl"', r'\1.step"', text)
    # Footprints left empty lose their models; the flash gets flatter.
    out, pos = [], 0
    for m in re.finditer(r'\n(?:\t|  )\(footprint "', text):
        if m.start() < pos:
            continue
        start = m.start() + 1
        end = sexpr_end(text, text.index("(", start))
        block = text[start:end]
        ref = footprint_ref(block)
        if ref in empty:
            while "(model " in block:
                a = block.index("(model ")
                block = block[:a] + block[sexpr_end(block, a):]
        elif ref == flash:
            block, n = re.subn(r"(\(scale\s*\(xyz [\d.]+ [\d.]+ )[\d.]+", rf"\g<1>{TSOP_HEIGHT}", block)
            assert n == 1, f"{ref}: expected one model scale"
        out.append(text[pos:start] + block)
        pos = end
    out.append(text[pos:])
    dst.write_text("".join(out), encoding="utf-8")


def textures(svg_dir, out_dir):
    width_mm = None
    for layer in LAYERS:
        svg = svg_dir / f"{layer}.svg"
        if width_mm is None:
            width_mm = float(re.search(r'width="([\d.]+)mm"', svg.read_text()).group(1))
        raw = out_dir / f"{layer}.raw.png"
        width = round(width_mm * PX_PER_MM)
        if shutil.which("rsvg-convert"):
            run(["rsvg-convert", "-w", str(width), "-b", "white", str(svg), "-o", str(raw)])
        else:
            run(["inkscape", str(svg), "-w", str(width), "-b", "white", "-o", str(raw)])
        img = ImageOps.invert(Image.open(raw).convert("L"))  # features white
        raw.unlink()
        img.save(out_dir / f"{layer}.png")
        if layer.endswith(".Cu"):
            # Soft copper for the relief under the mask.
            img.filter(ImageFilter.GaussianBlur(2.5)).save(out_dir / f"{layer}.soft.png")
            # Copper with the drill holes closed, at quarter size, so plated
            # hole walls can pick up the copper around them.
            small = img.resize((img.width // 4, img.height // 4), Image.BILINEAR)
            small.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MinFilter(9)) \
                 .save(out_dir / f"{layer}.closed.png")


def render_board(name, args):
    cfg = BOARDS[name]
    work = (args.work / name).resolve()
    layers = work / "layers"
    layers.mkdir(parents=True, exist_ok=True)
    board = work / cfg["pcb"].name
    glb = work / "board.glb"

    if not args.skip_export:
        kicad = tool("KICAD_CLI", "kicad-cli")
        patch_board(cfg["pcb"], board, cfg["empty"], cfg["flash"])
        shutil.copy(cfg["pcb"].with_suffix(".kicad_pro"), work)
        run([kicad, "pcb", "export", "glb", "-f", "--subst-models", "--cut-vias-in-body",
             "-o", native(kicad, glb), native(kicad, board)])
        for layer in LAYERS:
            run([kicad, "pcb", "export", "svg", "--mode-single", "--black-and-white",
                 "--exclude-drawing-sheet", "--page-size-mode", "2", "--drill-shape-opt", "2",
                 "-l", layer, "-o", native(kicad, layers / f"{layer}.svg"), native(kicad, board)])
        textures(layers, layers)

    config = work / "scene.json"
    config.write_text(json.dumps(dict(name=name, finish=args.finish)))
    blender = tool("BLENDER", "blender")
    args.out.mkdir(parents=True, exist_ok=True)
    cmd = [blender, "-b", "--factory-startup", "--python", native(blender, HERE / "scene.py"), "--",
           "--glb", native(blender, glb),
           "--layers", native(blender, layers), "--config", native(blender, config),
           "--out", native(blender, args.out.resolve()), "--views", args.views,
           "--samples", str(args.samples), "--width", str(args.width)]
    if args.save_blend:
        cmd += ["--save-blend", native(blender, work / "scene.blend")]
    run(cmd)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--boards", default=",".join(BOARDS), help=", ".join(BOARDS))
    ap.add_argument("--work", type=Path, default=REPO / "build" / "render")
    ap.add_argument("--out", type=Path, default=REPO / "img")
    ap.add_argument("--views", default="hero,top", help="hero, top, bottom")
    ap.add_argument("--finish", default="enig", choices=("enig", "hasl"),
                    help="pad finish: gold (enig) or tin (hasl); component leads stay tin")
    ap.add_argument("--samples", type=int, default=1024)
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--skip-export", action="store_true", help="reuse the KiCad exports in --work")
    ap.add_argument("--save-blend", action="store_true", help="also write scene.blend to --work")
    args = ap.parse_args()
    for name in (b.strip() for b in args.boards.split(",") if b.strip()):
        if name not in BOARDS:
            sys.exit(f"unknown board {name}; one of {', '.join(BOARDS)}")
        render_board(name, args)


if __name__ == "__main__":
    main()

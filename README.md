# Gameboy cartridges

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![License: CC BY-SA 4.0](https://img.shields.io/badge/License-CC%20BY--SA%204.0-blue.svg)](https://creativecommons.org/licenses/by-sa/4.0/)

Writable Game Boy cartridges with SST39SF0x0 flash. Write them with the
[Gameboy Cartridge Reader](https://github.com/ifilot/gameboy-cartridge-reader)
and its [GUI and command-line tools](https://github.com/ifilot/gameboy-cartridge-reader-gui).

<p align="center">
  <img src="img/render-sst39sf010-hero.png" width="49%" alt="The 32 KiB cartridge board with its SST39SF010 in TSOP32">
  <img src="img/render-atf1502-hero.png" width="49%" alt="The 512 KiB cartridge board with the ATF1502AS CPLD and the flash">
</p>

| Cartridge | ROM | Mapper | Write with | Current |
|---|---|---|---|---|
| [gb-cart-sst39sf010](gb-cart-sst39sf010/) | 32 KiB, ROM only | none | GUI | board rev 4 |
| [gb-cart-atf1502](gb-cart-atf1502/) | up to 512 KiB, 32 banks | ATF1502AS CPLD | `cartflash` | board rev 1, CPLD 1.0.0 |

## gb-cart-sst39sf010: 32 KiB, no mapper

The simplest writable cartridge: an SST39SF010 in a TSOP32 or PLCC32 package,
with no bank switching, for 32 KiB games. It uses the fast erase and write of
the SST39SF010, which makes it handy for prototyping and homebrew games.

<p align="center">
  <img src="img/render-sst39sf010-top.png" width="41%" alt="Top of the board, with the TSOP32 fitted and the PLCC32 footprint left empty">
</p>

## gb-cart-atf1502: 512 KiB with a CPLD mapper

An SST39SF010/020/040 (128, 256 or 512 KiB) with an ATF1502AS (TQFP-44) as
the mapper. The Game Boy can write the flash too, so games can keep save data
in flash.

<p align="center">
  <img src="img/render-atf1502-top.png" width="41%" alt="Top of the board: the ATF1502AS, the SST39SF0x0 and the pads of the 2x3 JTAG header">
</p>

| Folder | Contents |
|---|---|
| [pcb/](gb-cart-atf1502/pcb/) | KiCad project and Gerbers |
| [cpld/](gb-cart-atf1502/cpld/) | WinCUPL source `gbflash.pld`, simulation vectors `gbflash.si` and the fitted `gbflash.jed`; `diag.pld` is a diagnostic build for repairs |
| [testrom/](gb-cart-atf1502/testrom/) | Test ROM that checks the mapper and the flash from the Game Boy |

### Memory map

| Address | Read | Write |
|---|---|---|
| 0x0000-0x3FFF | flash bank 0 | flash (see below) |
| 0x2000-0x27FF | flash bank 0 | bank register (D0-D4); 0 selects bank 1 |
| 0x4000-0x7FFF | selected flash bank | flash (see below) |

The bank register is latched on the rising edge of WR and cleared by RESET.
The flash's write enable is WR in 0x0000-0x7FFF except in the register
window, or AUDIO (pin 31) from the reader. The flash only decodes A0-A14 for
its commands, so 0x5555 needs flash A14 = 1: the unlock sequence works only
while an odd bank is selected at 0x4000-0x7FFF.

### Building

The CPLD firmware needs WinCUPL (`C:\Wincupl`); `build.sh` runs it from WSL,
checks the simulation and fits the design:

```sh
gb-cart-atf1502/cpld/build.sh       # -> gbflash.jed
```

Program `gbflash.jed` into the ATF1502AS over JTAG. The test ROM needs
[GBDK-2020](https://github.com/gbdk-2020/gbdk-2020) 4.5.0 or later:

```sh
make testrom GBDK_HOME=~/gbdk       # -> build/testrom.gb (512 KiB, MBC1)
cartflash flash build/testrom.gb   # from gameboy-cartridge-reader-gui
```

### Test ROM

On a Game Boy, the test ROM runs these checks and ends with ALL OK:

1. **ID**: reads the flash ID through the unlock sequence (writes from the
   Game Boy reach the flash), which also gives the size.
2. **BANKS**: reads every byte of banks 1 to last against the pattern that
   `mkrom.py` wrote.
3. **REGISTER**: 0x2000-0x27FF sets the bank, D5-D7 are ignored, bank 0 reads
   as 1, and 0x2800-0x3FFF and 0xA000 leave the bank alone.
4. **ERASE** and **PROGRAM**: a sector in the last bank, which is kept free
   as scratch space.
5. **BOOTS**: a counter in flash that goes up by one on every power-on, to
   check that the writes last.

### Hardware notes

* Order the PCB with gold edge fingers (ENIG or hard gold). Bare copper
  fingers gave unreliable contacts that changed with every insertion.

## Versioning

* **Boards** have a revision number (rev 1, rev 2, ...) on the silkscreen
  and in the KiCad title block. Every board that goes to the fab gets the
  next number, however small the change; the commit with its Gerbers is
  tagged `<cartridge>-revN` (`sst39sf010-rev4`, `atf1502-rev1`).
* **CPLD logic** has a [semantic version](https://semver.org/) (`Revision`
  in the `.pld` header) with the memory map as its interface: MAJOR when
  something games or the flasher rely on changes, MINOR for a compatible
  addition, PATCH for a fix. Tagged `atf1502-cpld-vX.Y.Z`; the test ROM
  shares it and shows the major version it tests.

Each cartridge has a changelog that lists its board revisions and, for the
ATF1502, which board revisions each CPLD version fits (its pin assignment
follows the board): [gb-cart-sst39sf010](gb-cart-sst39sf010/CHANGELOG.md),
[gb-cart-atf1502](gb-cart-atf1502/CHANGELOG.md).

## Renders

The board images are rendered from the KiCad designs, so they can be
regenerated after a change to a board:

```sh
python3 render/render.py                    # both boards, hero and top view
python3 render/render.py --boards atf1502 --views hero --samples 64 --width 800
```

The script exports each board and its 3D models with `kicad-cli` (KiCad 10),
turns the copper, mask and silkscreen layers into textures, and renders the
scene in Blender 4.5 with Cycles on an NVIDIA GPU (OptiX or CUDA). It writes
`img/render-<board>-<view>.png`. The renders show the boards at their real
1.0 mm thickness (the files say 1.6 mm), the flash as a 1 mm TSOP (KiCad's
model is 1.7 mm tall), the sst39sf010 board with only the TSOP32 fitted, and
the atf1502 board without its JTAG header, which is only needed to program
the CPLD. The pads are gold (ENIG), as the edge fingers need; `--finish
hasl` shows them tinned. On WSL it uses the Windows installs of KiCad and
Blender; elsewhere, set `KICAD_CLI` and `BLENDER` if they are not on the
`PATH`. It also needs `rsvg-convert` (or Inkscape) and Pillow.

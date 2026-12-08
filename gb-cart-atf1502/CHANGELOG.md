# Changelog: gb-cart-atf1502

This cartridge has two things with their own version:

* **Board** (`pcb/`): a revision number, on the silkscreen and in the KiCad
  title block. Every board that goes to the fab gets the next number;
  its Gerbers are tagged `atf1502-revN`.
* **CPLD logic** (`cpld/gbflash.pld`, `Revision` in its header):
  [semantic versioning](https://semver.org/) with the memory map as its
  interface. MAJOR when something that games or the flasher rely on changes
  (the register window, bank 0 as bank 1, the write enables); MINOR for a
  compatible addition (such as save RAM); PATCH for a fix that leaves the
  map alone. Tagged `atf1502-cpld-vX.Y.Z`. The test ROM (`testrom/`) checks
  this memory map and shares its version.

The CPLD cannot tell which board it sits on, and its pin assignment follows
the routing of the board: each CPLD version lists the board revisions it
fits.

## Board

### rev 2 - 2026-12-08

- Mirrored the routing around the mounting hole, added the Shutter silkscreen,
  and aligned the pin labels with the gold fingers.
- Moved the continuous front solder-mask opening into the edge-connector
  footprint.
- Specified a 1.0 mm board with an ENIG finish for the gold contacts.

### rev 1 - 2026-11-20

The first board: an ATF1502AS (TQFP-44) as the mapper, an SST39SF010, 020
or 040 (TSOP-32, up to 512 KiB), and a 2x3 JTAG header for the CPLD.

Known issue: the edge fingers are bare copper, and the contacts were
unreliable and changed with every insertion. Rev 2 needs gold fingers (ENIG
or hard gold).

## CPLD logic

### [1.0.0] - unreleased

Boards: rev 1 and rev 2.

- Bank register at 0x2000-0x27FF (D0-D4, latched on the rising edge of WR,
  cleared by RESET); bank 0 selects bank 1.
- Flash A14-A18: the bank in 0x4000-0x7FFF, 0 in 0x0000-0x3FFF.
- Flash write enable: WR in 0x0000-0x7FFF outside the register window, or
  AUDIO from the reader.
- Test ROM: flash ID, every bank, the register window, erase, program and a
  boot counter in flash.

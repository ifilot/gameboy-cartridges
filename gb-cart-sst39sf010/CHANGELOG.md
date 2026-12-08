# Changelog: gb-cart-sst39sf010

The board has a revision number, on the silkscreen and in the KiCad title
block. Every board that goes to the fab gets the next number; its Gerbers
are tagged `sst39sf010-revN`.

## Board

### rev 5 - 2026-12-08

- Mirrored the routing around the mounting hole, added Shutter below the
  mushroom silkscreen, and aligned the pin labels with the gold fingers.
- Restored the ground thermal relief at PLCC footprint U1 pad 16.
- Specified a 1.0 mm board with an ENIG finish for the gold contacts.

### rev 4 - 2024-03-23

A 32 KiB ROM-only cartridge: an SST39SF010 in PLCC-32 or TSOP-32 (an
SST39SF020 or 040 fits too, of which the first 32 KiB is used), written by
the reader with AUDIO as the write enable. Revisions 1 to 3 predate this
repository.

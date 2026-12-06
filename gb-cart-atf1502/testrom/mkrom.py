"""Turn the 32 KiB test program into the 512 KiB gb-cart test image.

Bank 0 is the program (it must fit there). Banks 1..31 get the pattern that
main.c checks; the upper 8 KiB of banks 7, 15, 23 and 31 stay blank (0xFF),
since the last bank of a 128, 256 or 512 KiB flash is scratch space for the
write tests. The header becomes MBC1, 512 KiB, with both checksums.

usage: mkrom.py program.gb testrom.gb
"""
import sys

BANK = 0x4000
BANKS = 32


def pattern(b: int, o: int) -> int:
    return (o & 0xFF) ^ (o >> 8) ^ ((b * 0x1D) & 0xFF)


def main(src: str, dst: str) -> None:
    prog = open(src, "rb").read()
    upper = prog[BANK:2 * BANK]
    if len(prog) != 2 * BANK or len(set(upper)) > 1:
        sys.exit(f"{src}: the program must fit in bank 0 (0x0000-0x3FFF)")

    rom = bytearray(prog[:BANK])
    for b in range(1, BANKS):
        bank = bytearray(pattern(b, o) for o in range(BANK))
        if b % 8 == 7:
            bank[0x2000:] = b"\xFF" * 0x2000
        rom += bank

    rom[0x147] = 0x01                       # MBC1
    rom[0x148] = 0x04                       # 512 KiB
    rom[0x14D] = 0
    x = 0
    for i in range(0x134, 0x14D):
        x = (x - rom[i] - 1) & 0xFF
    rom[0x14D] = x
    rom[0x14E:0x150] = b"\0\0"
    rom[0x14E:0x150] = (sum(rom) & 0xFFFF).to_bytes(2, "big")

    open(dst, "wb").write(rom)
    print(f"{dst}: {len(rom) // 1024} KiB")


if __name__ == "__main__":
    main(*sys.argv[1:])

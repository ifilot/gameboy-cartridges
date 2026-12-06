/*
 * Test ROM for the gb-cart board (ATF1502AS mapper + SST39SF0x0 flash).
 *
 * mkrom.py fills banks 1..31 with a pattern that depends on the bank and
 * the address, so a wrong bank or a stuck address or data line shows up as
 * a mismatch. The upper 8 KiB of the banks 7, 15, 23 and 31 are left blank
 * (0xFF): the last bank of the chip is scratch space for the write tests.
 *
 *  1. ID        read the flash ID through the unlock sequence (writes from
 *               the Game Boy reach the flash), which also gives its size
 *  2. BANKS     read every byte of banks 1..last at 0x4000-0x7FFF
 *  3. REGISTER  0x2000-0x27FF sets the bank, D5-D7 are ignored, bank 0
 *               reads as 1, and 0x2800-0x3FFF and 0xA000 leave it alone
 *  4. ERASE     erase the sector at 0x6000 of the last bank, check 0xFF
 *  5. PROGRAM   program 256 bytes over that sector and check all of it
 *  6. BOOTS     a counter in the sector at 0x7000 of the last bank that
 *               goes up by one on every power-on: switch off and on to see
 *               that the writes last
 */
#include <gb/gb.h>
#include <gbdk/console.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define BANK_REG  (*(volatile uint8_t *)0x2000)
#define SCRATCH   ((volatile uint8_t *)0x6000)   /* sector for erase/program */
#define COUNTER   ((volatile uint8_t *)0x7000)   /* sector for the boot count */
#define SECTOR    4096u

/* The CPLD memory map this ROM tests: its MAJOR version (gbflash.pld). */
#define CPLD_MAJOR "1"

/* Shared with flash.s */
volatile uint8_t fl_cmd, fl_data, fl_status;
volatile uint16_t fl_addr;
volatile uint8_t fl_id[2];
volatile uint8_t chk_key, chk_pages;
volatile uint16_t chk_bad;

extern const uint16_t flash_code_size;
extern void flash_code(void);
extern void check_bank(void);

static uint8_t ram_code[128];
static uint8_t banks = 32;          /* from the ID; 8, 16 or 32 */
static uint8_t last;                /* the last bank: scratch space */
static uint8_t failures;

static void flash_run(uint8_t cmd, uint16_t addr, uint8_t data)
{
    fl_cmd = cmd;
    fl_addr = addr;
    fl_data = data;
    disable_interrupts();
    ((void (*)(void))ram_code)();
    enable_interrupts();
}

static void result(uint8_t ok)
{
    gotoxy(15, posy());             /* column 15..18: 19 would wrap */
    printf(ok ? "  OK\n" : "FAIL\n");
    if (!ok)
        failures++;
}

/* The byte mkrom.py put at offset o (0..0x3FFF) of bank b. */
static uint8_t pattern(uint8_t b, uint16_t o)
{
    return (uint8_t)o ^ (uint8_t)(o >> 8) ^ (uint8_t)(b * 0x1D);
}

/* Spot-check that bank b is mapped at 0x4000 (lower half only). */
static uint8_t is_bank(uint8_t b)
{
    static const uint16_t spots[] = {0x0000, 0x0001, 0x0555, 0x0AAA, 0x1234, 0x1FFF};
    uint8_t i;
    for (i = 0; i < sizeof spots / sizeof spots[0]; i++)
        if (((volatile uint8_t *)0x4000)[spots[i]] != pattern(b, spots[i]))
            return 0;
    return 1;
}

static void test_id(void)
{
    BANK_REG = 1;                   /* odd: 0x5555 needs flash A14 = 1 */
    flash_run(0x90, 0, 0);
    printf("ID %hx %hx", fl_id[0], fl_id[1]);
    if (fl_id[0] == 0xBF && fl_id[1] >= 0xB5 && fl_id[1] <= 0xB7) {
        banks = 8u << (fl_id[1] - 0xB5);
        printf(" %uK", banks * 16u);
        result(1);
    } else {
        printf(" ?");               /* keep going as if it were 512 KiB */
        result(0);
    }
    last = banks - 1;
}

static void test_banks(void)
{
    uint8_t b;

    printf("BANKS ");
    for (b = 1; b < banks; b++) {
        BANK_REG = b;
        chk_key = (uint8_t)(b * 0x1D);
        chk_pages = (b & 7) == 7 ? 0x20 : 0x40;
        check_bank();
        if (chk_bad) {
            printf("\n bank %hu %x=%hx", b, chk_bad, *(volatile uint8_t *)chk_bad);
            result(0);
            return;
        }
        if ((b & 3) == 0)
            putchar('.');
    }
    result(1);
}

static void test_register(void)
{
    uint8_t ok = 1;

    printf("REGISTER");
    BANK_REG = 5;
    ok &= is_bank(5);
    *(volatile uint8_t *)0x2800 = 2;    /* outside the window: no effect */
    *(volatile uint8_t *)0x3000 = 3;
    *(volatile uint8_t *)0x3FFF = 4;
    *(volatile uint8_t *)0xA000 = 6;
    ok &= is_bank(5);
    *(volatile uint8_t *)0x27FF = 6;    /* last address of the window */
    ok &= is_bank(6);
    BANK_REG = 0xE3;                    /* D5-D7 ignored: bank 3 */
    ok &= is_bank(3);
    BANK_REG = 0;                       /* bank 0 reads as 1 */
    ok &= is_bank(1);
    result(ok);
}

static void test_erase_program(void)
{
    uint16_t i, o;
    uint8_t ok;

    BANK_REG = last;

    printf("ERASE");
    flash_run(0x80, (uint16_t)SCRATCH, 0);
    ok = fl_status == 0;
    for (i = 0; ok && i < SECTOR; i++)
        ok = SCRATCH[i] == 0xFF;
    result(ok);

    /* 256 bytes, one in every 16, each at a different low nibble, so that
     * A0..A11 all vary; the rest of the sector must stay 0xFF. */
    printf("PROGRAM");
    ok = 1;
    for (i = 0; ok && i < 256; i++) {
        flash_run(0xA0, (uint16_t)SCRATCH + i * 16 + (i & 15), (uint8_t)i ^ 0xA5);
        ok = fl_status == 0;
    }
    for (o = 0; ok && o < SECTOR; o++) {
        i = o >> 4;
        ok = SCRATCH[o] == ((o & 15) == (i & 15) ? ((uint8_t)i ^ 0xA5) : 0xFF);
    }
    result(ok);
}

/* Boots so far: the number of 0x00 bytes at the start of the sector. */
static void boot_counter(void)
{
    uint16_t n = 0;

    BANK_REG = last;
    while (n < SECTOR && COUNTER[n] == 0x00)
        n++;
    if (n == SECTOR || COUNTER[n] != 0xFF) {    /* full, or never used */
        flash_run(0x80, (uint16_t)COUNTER, 0);
        n = 0;
    }
    flash_run(0xA0, (uint16_t)COUNTER + n, 0x00);
    printf("BOOTS %u", n + 1);
    result(fl_status == 0 && COUNTER[n] == 0x00);
}

void main(void)
{
    printf("GB-CART TEST\nfor CPLD " CPLD_MAJOR ".x");
    gotoxy(0, 3);
    if (flash_code_size > sizeof ram_code) {
        printf("flash code too big\n");
        return;
    }
    memcpy(ram_code, (const void *)flash_code, flash_code_size);

    test_id();
    test_banks();
    test_register();
    test_erase_program();
    boot_counter();

    BANK_REG = 1;
    if (failures)
        printf("\n%hu FAILED\n", failures);
    else
        printf("\nALL OK\n");
    printf("\nswitch off and on:\nBOOTS goes up by 1");
}

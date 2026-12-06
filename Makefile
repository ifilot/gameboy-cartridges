# Test image for the ATF1502AS flash cartridge (gb-cart-atf1502), built with
# GBDK-2020. GBDK_HOME points at an unpacked GBDK-2020 release (4.5.0 or
# later). The CPLD firmware is built separately: gb-cart-atf1502/cpld/build.sh.

GBDK_HOME ?= $(HOME)/gbdk
LCC       = $(GBDK_HOME)/bin/lcc
PYTHON   ?= python3

TESTDIR = gb-cart-atf1502/testrom
TESTROM = build/testrom.gb
TESTSRC = $(TESTDIR)/main.c $(TESTDIR)/flash.s

.PHONY: all testrom clean

all: testrom

testrom: $(TESTROM)

# 32 KiB program in bank 0, then mkrom.py adds the test pattern in banks
# 1..31 and makes the header MBC1, 512 KiB.
$(TESTROM): $(TESTSRC) $(TESTDIR)/mkrom.py Makefile
	@mkdir -p build/testrom
	$(LCC) -Wl-m -Wm-yn"CARTTEST" -o build/testrom/program.gb $(TESTSRC)
	$(PYTHON) $(TESTDIR)/mkrom.py build/testrom/program.gb $@

clean:
	rm -rf build

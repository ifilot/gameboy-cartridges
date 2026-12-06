;; SST39SF0x0 commands for the gb-cart test ROM.
;;
;; flash_code is copied to WRAM and run from there: while the flash erases,
;; programs or shows its ID, a read returns status bits instead of code, so
;; nothing may run from ROM until it is done. Hence only relative jumps
;; (JR) between flash_code and flash_code_end, and no CALL.
;;
;; In:  fl_cmd   0x90 read the ID into fl_id[0..1]
;;               0x80 erase the 4 KiB sector at fl_addr
;;               0xA0 program fl_data at fl_addr
;;      fl_addr  a Game Boy address in 0x4000-0x7FFF (the selected bank)
;; Out: fl_status 0 done, 1 the flash stayed busy (about 1 s)
;;
;; The caller disables interrupts and selects an odd bank: 0x5555 lies in
;; the banked area and needs flash A14 = 1. The cartridge's CPLD only looks
;; at flash A0..A14 for commands, so any odd bank will do.

        .module flash

        .globl  _fl_cmd, _fl_addr, _fl_data, _fl_id, _fl_status

        UNLOCK1 = 0x5555
        UNLOCK2 = 0x2AAA

        .macro  UNLOCK
        ld      a, #0xAA
        ld      (UNLOCK1), a
        ld      a, #0x55
        ld      (UNLOCK2), a
        .endm

        .area   _CODE

_flash_code_size::
        .dw     _flash_code_end - _flash_code

_flash_code::
        ld      a, (_fl_cmd)
        ld      c, a
        UNLOCK
        ld      a, c
        ld      (UNLOCK1), a            ; 0x90, 0x80 or 0xA0
        cp      #0x90
        jr      z, 7$

        ld      hl, #_fl_addr
        ld      a, (hl+)
        ld      h, (hl)
        ld      l, a
        ld      a, c
        cp      #0xA0
        jr      z, 2$

        UNLOCK                          ; erase: second half, then the sector
        ld      a, #0x30
        ld      (hl), a
        jr      3$

2$:     ld      a, (_fl_data)           ; program one byte
        ld      (hl), a

3$:     ld      de, #0                  ; busy while DQ6 toggles
4$:     ld      a, (hl)
        ld      b, a
        ld      a, (hl)
        xor     b
        and     #0x40
        jr      z, 5$
        dec     de
        ld      a, d
        or      e
        jr      nz, 4$
        ld      a, #1
        jr      6$
5$:     xor     a
6$:     ld      (_fl_status), a
        ret

7$:     ld      a, (0x0000)             ; ID mode: maker, then device
        ld      (_fl_id), a
        ld      a, (0x0001)
        ld      (_fl_id + 1), a
        ld      a, #0xF0                ; back to reading
        ld      (UNLOCK1), a
        xor     a
        ld      (_fl_status), a
        ret
_flash_code_end::

;; check_bank: compare 0x4000.. with the pattern of mkrom.py, from ROM.
;; In:  chk_key    the bank's key (bank * 0x1D)
;;      chk_pages  how many 256-byte pages (0x40 = all 16 KiB)
;; Out: chk_bad    0, or the address of the first wrong byte

        .globl  _chk_key, _chk_pages, _chk_bad

_check_bank::
        ld      hl, #0x4000
        ld      a, (_chk_key)
        ld      d, a
        ld      a, (_chk_pages)
        ld      b, a
        ld      c, #0                   ; C = page (address bits 8..13)
1$:     ld      a, c
        xor     d
        ld      e, a                    ; E = page ^ key
2$:     ld      a, l                    ; expected: low byte ^ page ^ key
        xor     e
        cp      (hl)
        jr      nz, 3$
        inc     l
        jr      nz, 2$
        inc     h
        inc     c
        dec     b
        jr      nz, 1$
        ld      hl, #0
3$:     ld      a, l
        ld      (_chk_bad), a
        ld      a, h
        ld      (_chk_bad + 1), a
        ret

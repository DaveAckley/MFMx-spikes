/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "DefinedConstants.h"
        
        /*.equ STACK_CANARY,0x11a2b30d*/
        .section .jumpstart,"ax",@progbits
        .global _start
        .type   _start, @function

_start:
        .cfi_startproc
        .cfi_undefined ra /* "Inform the debugger that there is nowhere to backtrace past _start." */
	
	.global t0_setup
	.global t1_setup
	.global t2_setup
	.global nc_setup

        # B must be first, at addr 0, as RISCV B has fixed reset address of zero.
        # The others' addresses are DefinedConstants.h's T6_ENTRY_*, which
        # the host sets (OurTLBs::resetTheFleet); _BUD.ld.in checks them.
b_setup: j b_init               # B entrypoint is addr 0 word 0
t0_setup: j t0_init             # T0 entrypoint T6_ENTRY_T0 = 0x04
t1_setup: j t1_init             # T1 entrypoint T6_ENTRY_T1 = 0x08
t2_setup: j t2_init             # T2 entrypoint T6_ENTRY_T2 = 0x0c
        # 0x10..0x1F EMPTY: Blackhole ARC firmware 19.3.0+ writes a counter
        # at 0x10..0x13 (DefinedConstants.h T6_ARC_HOLE_*; NC was at 0x10
        # until 2026-12-16)
	.global arc_hole
arc_hole: .skip T6_ARC_HOLE_END - T6_ARC_HOLE_START
nc_setup: j nc_init             # NC entrypoint T6_ENTRY_NC = 0x20

	.cfi_endproc
	
#        .section .data
	.balign 64              # 64B alignment for phaser
        .global PHASER
PHASER: .skip 64                # reserve 64 bytes
	
	# Not setting up gp until pretty late, so:
	.option push
	.option norelax

        .section .endstart,"ax",@progbits
        .cfi_startproc
        .cfi_undefined ra /* "Inform the debugger that there is nowhere to backtrace past _start." */
b_init:
	/* Sat Jul 25 02:07:05 2026 used to be s0:hartnum but we're trying -fno-omit-frame-pointer */
	li s1,0                 # we are hart 0 == HARTNUM_B
	la sp, __stack_top8K    # we've got 8k fastram 	
	# zero bss for everybody
        la t1, __bss_start
        la t2, __bss_end
1:      beq t1,t2,2f
        sw x0,(t1)
        addi t1, t1, 4
        j 1b
2:      ## OTHER FIVE-BABIES-LEVEL SETUP?

        la a0, __hostblock_start  # arg 1 is struct HOSTBLOCK *
	call t6inithostblock      # Customize the host block on hartb only 

	j 4f ## DEBUG - SKIP CTORS 
	
        ## RUN C++ STATIC CTORS!
        la a0, __init_array_start /* Load start address of .init_array */
        la a1, __init_array_end   /* Load end address of .init_array */
        beq a0, a1, 4f            /* Skip loop if none */
3:      
        lw t0, (a0)        /* Load function pointer from .init_array */
        jalr t0            /* Call the constructor function */
        addi a0, a0, 4     /* Increment pointer to next constructor */
        blt a0, a1, 3b
4:      
	la a0, __hostblock_start  # arg 1 is struct HOSTBLOCK *
	call t6otherinits      # Run any other one-time inits, on hartb only

        ## ANY IMAGEBLOCK SETUP NEEDED?
        # XXX
	
        ## READY TO ROCK
        la t1, 0xFFB121B0   # RISCV_DEBUG_REG_SOFT_RESET_0
	lw t2,(t1)          # Get current flags
	#li t3, (0xffffffff^(1<<11)) # mask to release only B(11) (already released)
	#li t3, (0xffffffff^(1<<11)^(1<<18)) # mask to release only B(11) and NC(18)
	#li t3, (0xffffffff^(1<<11)^(1<<12)^(1<<18)) # mask to release only B(11), T0(12) and NC(18)
	li t3, (0xffffffff^(1<<11)^(1<<12)^(1<<13)^(1<<14)^(1<<18)) # mask to release B(11) T0-T2 (12-14) and NC(18)     
        and t2,t2,t3
	sw t2,(t1)          # release selected
	# sw x0,(t1)          # release all
        j exit_setup
        ## END OF HARTB-ONLY CODE

t0_init:
        li s1,1                 # we are hart 1 == HARTNUM_T0
	la sp, __stack_top4K    # we've got 4k fastram 	
	j exit_setup

t1_init:
        li s1,2                 # we are hart 2 == HARTNUM_T1
	la sp, __stack_top4K    # we've got 4k fastram 	
	j exit_setup
	
t2_init:
        li s1,3                 # we are hart 3 == HARTNUM_T2
	la sp, __stack_top4K    # we've got 4k fastram 	
	j exit_setup
	
nc_init:
        li s1,4                 # we are hart 4 == HARTNUM_NC
	la sp, __stack_top8K    # we've got 8k fastram 	
	# FALL THROUGH: j exit_setup
        
exit_setup:  ## ALL HARTS COME THROUGH HERE
	
	## UNCOMMENT NEXT TWO INSNS TO DISABLE L0 CACHE ON ALL HARTS
	li x1, 8                # DEBUG get bit 3 set
        csrrs x0, 0x7c0, x1     # DEBUG set DisLowCash to disable L0 data cache

	# Finally initialize global pointer (same for all harts)
	lui gp,%hi(__global_pointer$)
	addi gp,gp,%lo(__global_pointer$)
	.option pop

	## fastram zeroes automagically? - "When the RISCV comes out
	## of reset, the local data RAM will spend up to 2048 clock
	## cycles resetting its contents to zero."

	##### fAll SETUP. See FastLocal.h, ImageBlock.h, HostBlock.h
	la t1, __fast_start     # get local ptr
	la t2, __hostblock_start # get hb ptr
	sb s1,(t1)              # set fast[0] 0..7 to hartnum
        lhu t3,24(t2)           # get hb.mNoC0
        sh t3,2(t1)             # stash in fAll.mNoC0
	li t2, T6_IMAGE_BLOCK_ADDR  # get ImageBlockHeader address
	lb t3,1(t2)             # get IBH.mImageCode
        sb t3,8(t1)             # stash in fAll.mImageCode
        lb t3,2(t2)             # get IBH.mEntries
        sb t3,9(t1)             # stash in fAll.mEntries

 	# Put stack canaries in ALL of this hart's free stack: from the end of its
	# fastram data (linker symbol __fastram_X_end, 16 aligned) up to sp.
	# The stack is empty here, so nothing below sp is live.
	li t3,1
	la t1,__fastram_b_end   # hart 0 (B)
	beq s1,x0,5f
	la t1,__fastram_0_end   # hart 1 (T0)
	beq s1,t3,5f
	li t3,2
	la t1,__fastram_1_end   # hart 2 (T1)
	beq s1,t3,5f
	li t3,3
	la t1,__fastram_2_end   # hart 3 (T2)
	beq s1,t3,5f
	la t1,__fastram_n_end   # hart 4 (NC)
5:      li t2, STACK_CANARY     # canary value
1: 	sw t2,(t1)              # you get a canary
        addi t1, t1, 4          # and YOU get a canary
        bne t1,sp,1b            # AND
        ## FALL THROUGH	
	
runmain:        
        ## Set up outermost call frame for debuggability
        andi sp, sp, -16        # ensure 16 byte alignment
        addi sp, sp, -16        # allocate four words (really, need FOUR?)
        sw x0,8(sp)             # 0 -> saved fp
        sw x0,12(sp)            # 0 -> saved ra
        addi fp,sp,16           # fp = CFA = original (aligned) sp
        la a0, __hostblock_start  # arg is struct HOSTBLOCK *
	call t6main

	/* if/when they return, mark us as done */
	la s2, __hostblock_start+4  # get host block, skipping HBMAGIC
	sh2add t1, s1, s2            # t1: addr of mPerHartStatus[s1] 
	addi t0,s1,1            # get s1 + 1
        sw t0,0(t1)             # stick it in finish loc

        #### DEBUG: BLOW THE MAGIC IF NOCs 0 ON HARTB
	j 2f                    # SKIP ALL THIS WE FIGGERED IT OUT
        
	bne s1, x0, 2f          # skip all this unless B
        la s2, __hostblock_start  # get host block 
	li s3,250
	lbu t0,24(s2)           # get xpos
        beq t0,x0,1f            # blow magic if it's zero
	sb s3,24(s2)            # change it to illegal but known
        lbu t0,25(s2)           # get ypos
        bne t2,x0,2f            # fall though if zero
1:      lw t0,(s2)              # get magic
        addi t0,t0,16           # BLOW THE MAGIC
        sw t0,(s2)
2:      fence
done:   j done                  # "HALT"
        .cfi_endproc
	
	.global t6hangprep
        .type   t6hangprep, @function

	.cfi_startproc
t6hangprep:
        la t0, __fast_start     # addr of stashed hartnum
	lbu t0,0(t0)             # get hartnum
	la t2, __hostblock_start+4  # get host block, skipping HBMAGIC
	sh2add t1, t0, t2       # t1: addr of mPerHartStatus[hartnum] 
        sw a0,0(t1)             # store arg
	li t1,1                 # get 1
	sll t1,t1,t0            # get 1<<hartnum
	lbu a0,23(t2)           # get mFails from hostblock+27
	or a0,a0,t1             # include 1<<hartnum in mFails
        sb a0,23(t2)            # (we explicitly ignore races here)
        ret                     # end of t6hang preparations
        .cfi_endproc
	
	# Stack canary scan.  Hart number -> a1 = bottom (end of that hart's
	# fastram data, where the free stack region starts), a2 = top; then walk
	# up from the bottom to the first word that is not STACK_CANARY: that
	# address is the deepest the stack ever got (a0).  All of the free stack is
	# filled at boot (exit_setup), so this is a TRUE high-water mark, and the
	# canary at the very bottom being gone means the stack hit the data.
	.macro STACKSCAN               # in: nothing.  out: a0 first non-canary addr, a1 bottom, a2 top
        la a0, __fast_start     # addr of stashed hartnum
	lbu a0,0(a0)            # get hartnum
        la a2,__stack_top8K     # assume 8k stack
        la a1,__fastram_b_end
	beq a0,x0,1f            # hart b (0)
        la a2,__stack_top4K
        la a1,__fastram_0_end
	li t0,1
	beq a0,t0,1f            # hart t0 (1)
        la a1,__fastram_1_end
	li t0,2
	beq a0,t0,1f            # hart t1 (2)
        la a1,__fastram_2_end
	li t0,3
	beq a0,t0,1f            # hart t2 (3)
        la a2,__stack_top8K     # else hart nc (4)
        la a1,__fastram_n_end
1:      mv a0,a1                # start at stack bottom
	li t1, STACK_CANARY     # t1 = what we're looking for
2:      bgeu a0,a2,3f           # reached the top: no canary was touched
        lw t3,(a0)              # t3 = next word
        bne t3,t1,3f            # done at first non canary
        addi a0,a0,4            # increment to next
        j 2b
3:
	.endm

	.global estimateStackUsage
        .type   estimateStackUsage, @function
	.cfi_startproc
estimateStackUsage:             # bytes of stack used at the high-water mark
	STACKSCAN
        sub a0,a2,a0            # top - first non-canary
	ret
	.cfi_endproc

	.global estimateStackHeadroom
        .type   estimateStackHeadroom, @function
	.cfi_startproc
estimateStackHeadroom:          # bytes of untouched canary above the data; 0 = overflow
	STACKSCAN
        sub a0,a0,a1            # first non-canary - bottom
	ret
	.cfi_endproc
        
	.global addrPHASERBlock
        .type   addrPHASERBlock, @function
	.section .text

	.cfi_startproc
addrPHASERBlock:
        la a0, PHASER           # addr of PhaserBolt from host
	ret
	.cfi_endproc



ENTRY(entry)
SECTIONS {
    . = 0xa1000000;
    .text : { KEEP(*(.text.entry)) *(.text*) *(.rodata*) }
    .data : { *(.data*) }
    .bss : { *(.bss*) }
    /DISCARD/ : { *(.reginfo) *(.MIPS.abiflags) *(.comment) *(.note*) *(.pdr*) }
}
ASSERT(SIZEOF(.text)<4096, "Receiver too large")
ASSERT(SIZEOF(.data)==0 && SIZEOF(.bss)==0, "Only stack and registers are supported")

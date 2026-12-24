#!/bin/bash
set -euo pipefail
cd /linux
file=drivers/mmc/host/mtk-sd.c
test -f "$file.upstream" || cp "$file" "$file.upstream"
cp "$file.upstream" "$file"
# Refresh patch 1's context for the additional 7.4 capability field.
for patchfile in /work/patches/831-*.patch; do
    if [[ "$patchfile" == *831-01-* ]]; then
        sed '/^+\s*bool mips_mt762x;$/a\ \tbool support_spm_res_release;
s/^@@ -448,6 +453,7/@@ -448,7 +453,8/' "$patchfile" | patch --batch -p1
    else
        patch -p1 --batch <"$patchfile"
    fi
done
python3 - <<'PY'
from pathlib import Path
p=Path('drivers/mmc/host/mtk-sd.c')
s=p.read_text()
assert 'bool mips_mt762x;' in s
s=s.replace('#include <linux/module.h>', '''#include <linux/module.h>
#ifdef CONFIG_SOC_MT7620
#include <asm/mach-ralink/ralink_regs.h>
#endif''',1)
k='/* Allocate MMC host for this device */'
assert s.count(k)==1
s=s.replace(k,'''/* Switch shared EPHY1-4 pads to the digital SDXC function on MT7688. */
#ifdef CONFIG_SOC_MT7620
	if (of_machine_is_compatible("onion,omega2+") &&
	    of_device_is_compatible(pdev->dev.of_node, "mediatek,mt7620-mmc")) {
		u32 before = rt_sysc_r32(0x3c);

		rt_sysc_m32(0, GENMASK(20, 17), 0x3c);
		dev_info(&pdev->dev, "Omega SDXC pads %08x -> %08x, mux %08x\\n",
			 before, rt_sysc_r32(0x3c), rt_sysc_r32(0x60));
	}
#endif
	'''+k)
s=s.replace('ret = mmc_add_host(mmc);','''dev_info(&pdev->dev, "registering SD host, source %u Hz, irq %d\\n",
		 host->src_clk_freq, host->irq);
	ret = mmc_add_host(mmc);''')
p.write_text(s)
PY
diff -u --label a/"$file" --label b/"$file" "$file.upstream" "$file" >/work/build/mtk-sd-final.diff || test "$?" -eq 1

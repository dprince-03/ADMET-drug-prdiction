# 15 — Embedded Systems, OS Engineering, Device Drivers

---

## 1. Embedded firmware — bare metal / RTOS (C, CMake)
```
firmware/
├── CMakeLists.txt  CMakePresets.json
├── cmake/toolchains/arm-none-eabi.cmake
├── app/                          # application logic (hardware-independent where possible)
│   ├── main.c
│   ├── tasks/                    # RTOS tasks (FreeRTOS/Zephyr threads)
│   └── state_machines/
├── drivers/                      # device drivers for external chips (sensor, display, radio)
├── bsp/ (board/)                 # board support: pin mapping, clock config, per-board folders
│   ├── board_rev_a/
│   └── board_rev_b/
├── hal/                          # vendor HAL/CMSIS (vendored or submodule) — wrap, don't sprinkle calls everywhere
├── middleware/                   # filesystems (littlefs), USB stacks, protocol stacks, crypto
├── bootloader/                   # MCUboot or custom: signed images, A/B slots, rollback
├── config/                       # compile-time config headers, Kconfig fragments
├── linker/                       # .ld scripts, memory map
├── tests/
│   ├── unit/                     # host-run tests (Unity/CppUTest) with HAL mocks
│   └── hil/                      # hardware-in-the-loop scripts
└── tools/                        # flashing, provisioning, log decoding
```

## 2. Zephyr application (west)
```
my-zephyr-app/
├── west.yml                      # manifest: pins Zephyr + modules
├── app/
│   ├── CMakeLists.txt
│   ├── prj.conf                  # Kconfig options
│   ├── app.overlay               # devicetree overlay
│   ├── boards/<board>.overlay  <board>.conf
│   ├── sysbuild.conf             # MCUboot + app images
│   └── src/main.c
├── drivers/  dts/bindings/       # out-of-tree drivers + bindings
└── tests/                        # Twister test suites
```
Rust alternatives: **Embassy** (async, `embassy-executor`) or RTIC, with crates per board/peripheral, `memory.x`, `.cargo/config.toml` target settings, `probe-rs` for flashing.

**Embedded must-haves:** hardware abstraction boundary so logic is host-testable; watchdog; brown-out handling; secure boot + signed OTA with rollback; unique per-device credentials; static analysis (MISRA C where required); memory budget reports per build; reproducible toolchain (container or pinned SDK).

## 3. Embedded Linux (Yocto / Buildroot)
```
yocto/
├── layers/
│   ├── meta-acme/                # your layer
│   │   ├── conf/layer.conf
│   │   ├── recipes-bsp/  recipes-kernel/linux/  recipes-core/images/acme-image.bb
│   │   └── recipes-apps/myapp/myapp_1.0.bb
│   ├── meta-<vendor-bsp>/        # pinned submodules / kas config
│   └── poky/
├── kas/acme.yml                  # reproducible build config
└── docs/
```

---

## 4. OS kernel / hobby or research OS
```
myos/
├── kernel/
│   ├── arch/
│   │   ├── x86_64/               # boot entry, GDT/IDT, paging, context switch (asm + C/Rust)
│   │   └── aarch64/
│   ├── boot/                     # Limine/Multiboot2/UEFI handoff
│   ├── mm/                       # physical frame allocator, virtual memory, heap
│   ├── sched/                    # processes/threads, scheduler
│   ├── syscall/                  # syscall table and ABI
│   ├── fs/                       # VFS, initramfs, ext2/FAT
│   ├── drivers/                  # timer, serial, keyboard, storage (AHCI/NVMe), virtio
│   ├── ipc/  net/
│   ├── lib/                      # kernel-safe utilities (no libc)
│   └── linker.ld
├── userspace/
│   ├── libc/                     # or port musl/newlib
│   ├── init/
│   └── apps/
├── tools/                        # image builder, symbol tools
├── tests/                        # QEMU-based integration tests, kernel unit tests
├── Makefile / build.rs / meson
└── docs/                         # memory map, boot protocol, syscall ABI
```
Rust OS projects follow the same split with `#![no_std]` crates per subsystem and a custom target JSON. Always test in **QEMU** first; gdb stub for debugging.

## 5. Linux kernel driver (out-of-tree module)
```
acme-driver/
├── Kbuild                        # obj-m := acme.o ; acme-y := core.o pci.o chardev.o
├── Makefile                      # make -C /lib/modules/$(uname -r)/build M=$(PWD)
├── core.c  pci.c  chardev.c
├── acme.h                        # private
├── include/uapi/linux/acme.h     # user-space ABI (ioctls) — stable forever once shipped
├── dkms.conf                     # rebuild on kernel upgrades
├── dt-bindings/                  # devicetree YAML schema (embedded platforms)
├── tests/                        # kselftest-style or user-space tests against the char device
└── Documentation/
```
**Rules:** follow kernel coding style (`scripts/checkpatch.pl`), use managed resources (`devm_*`), proper locking and error unwinding, no floating point, sparse/smatch clean, upstream if you can (out-of-tree drivers break every kernel release). Rust-for-Linux drivers are possible for subsystems with Rust abstractions.

## 6. Windows driver (KMDF/UMDF, WDK)
```
AcmeDriver/
├── AcmeDriver.sln
├── AcmeDriver/                   # driver project
│   ├── Driver.c  Device.c  Queue.c   # DriverEntry, EvtDeviceAdd, I/O queue callbacks
│   ├── Public.h                  # IOCTLs and GUIDs shared with user mode
│   ├── Trace.h                   # WPP tracing
│   └── AcmeDriver.inf            # install information
├── AcmeApp/                      # user-mode test/control app
└── tests/                        # HLK/Driver Verifier configs
```
Prefer **UMDF** (user mode) when possible — a bug can't crash the system. Ship with Driver Verifier clean runs, CodeQL/SDV static analysis, and Microsoft attestation/HLK signing.

## 7. macOS
Kernel extensions are deprecated; use **DriverKit** (system extensions in user space) with an app container that installs them, entitlements, and notarisation.

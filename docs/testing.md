# How the system is tested

`make test` boots `output/images` in QEMU, logs in over the serial console and runs the
checks in `tests/boot_test.py`. It exits with an error if any check fails. The VM uses a
throwaway disk snapshot and QEMU's private user network.

| File in `tests/results/` | Contents |
| --- | --- |
| `boot.log` | The unedited serial console of the last test run |
| `results.json` | Each check with its measured value |
| `reproducible.txt` | Image hashes from two clean builds |
| `build-environment.txt` | The host and tool versions used, and the build time |

`make reproducible` compiles everything twice and compares the kernel and root filesystem
images. Expect it to take twice the time of one build.

# Kestrel OS top-level build. Run `make help` for the targets.
BR := $(MAKE) -C $(CURDIR)/upstream/buildroot O=$(CURDIR)/output \
	BR2_EXTERNAL=$(CURDIR)/external BR2_DL_DIR=$(CURDIR)/dl

.PHONY: help deps upstream config build run test reproducible legal-info clean

help:
	@echo "make deps          check host tools"
	@echo "make build         fetch pinned Buildroot, configure and build the images"
	@echo "make run           boot the image in QEMU (Ctrl-A X quits)"
	@echo "make test          boot in QEMU and verify the system"
	@echo "make reproducible  build twice from clean and compare (slow)"
	@echo "make legal-info    collect upstream licenses and sources"
	@echo "make clean         delete output/ (downloads are kept)"

deps:
	@scripts/check-deps.sh

upstream: deps
	@scripts/fetch-buildroot.sh

config: upstream
	$(BR) kestrel_x86_64_defconfig

build: config
	$(BR)

run:
	@scripts/run-qemu.sh

test:
	python3 tests/boot_test.py

reproducible:
	scripts/check-reproducible.sh

legal-info: config
	$(BR) legal-info

clean:
	rm -rf output

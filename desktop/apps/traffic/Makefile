# Builds the counter behind the monitor's traffic page. Needs clang, gcc and libbpf-dev.
CFLAGS ?= -O2 -Wall -Wextra -fstack-protector-strong -D_FORTIFY_SOURCE=3 -Wl,-z,relro,-z,now
MACHINE := $(shell gcc -dumpmachine)
DIR = $(DESTDIR)/usr/lib/valcon-apps

all: valcon-traffic traffic.bpf.o

valcon-traffic: traffic.c traffic.h
	$(CC) $(CFLAGS) $< -o $@ -lbpf

traffic.bpf.o: traffic.bpf.c traffic.h
	clang -O2 -g -Wall -target bpf -I/usr/include/$(MACHINE) -c $< -o $@

install: all
	install -D -m 755 valcon-traffic $(DIR)/valcon-traffic
	install -D -m 644 traffic.bpf.o $(DIR)/traffic.bpf.o

clean:
	rm -f valcon-traffic traffic.bpf.o

.PHONY: all install clean

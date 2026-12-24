/* Loads the counter into the kernel while a monitor listens, and passes on what it saw.
 *
 * systemd starts this when a monitor opens /run/valcon-traffic, and it ends with the last one,
 * so nothing is counted while nobody looks. It takes no commands: what a monitor sends is
 * ignored. The counter is bound to this process, and the kernel removes it when this ends.
 */
#define _GNU_SOURCE
#include <bpf/bpf.h>
#include <bpf/libbpf.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>
#include "traffic.h"

#define LISTEN 3	/* the first socket that systemd passes on */
#define MOST 8		/* monitors at the same time */
#define ROOM 4000000	/* bytes that a monitor may be behind */
#define AT_ONCE 512	/* flows in one message */
#define LOOK 250000000LL	/* nanoseconds between two looks at the counters */
#define LOOKS 4		/* in each second */

static struct pollfd at[1 + MOST + 1];	/* the listening socket, the monitors, and then the new sockets */
static int count;

/* A monitor that waits for an answer learns at once that there is none. If it stayed in the
 * queue, systemd would start this again and again. */
static void die(const char *what)
{
	int fd;

	fprintf(stderr, "valcon-traffic: %s: %s\n", what, strerror(errno));
	while ((fd = accept4(LISTEN, NULL, NULL, SOCK_CLOEXEC)) >= 0)
		close(fd);
	exit(1);
}

/* Since Linux 6.16 only programs with more rights may ask for the name of a process, and this one
 * should not have them. The monitor then looks at the process itself, as soon as it makes a socket. */
static struct bpf_object *load(const char *file, int may_ask_name)
{
	struct bpf_object *o = bpf_object__open_file(file, NULL);
	struct bpf_map *constants = o ? bpf_object__find_map_by_name(o, ".rodata") : NULL;
	size_t size = 0;
	int *value = constants ? bpf_map__initial_value(constants, &size) : NULL;

	if (value && size == sizeof(*value)) {
		*value = may_ask_name;
		if (!bpf_object__load(o))
			return o;
	}
	bpf_object__close(o);
	return NULL;
}

static long long now(void)
{
	struct timespec t;

	clock_gettime(CLOCK_BOOTTIME, &t);
	return t.tv_sec * 1000000000LL + t.tv_nsec;
}

/* Tell every monitor. One that does not keep up is let go, and can come back. */
static void tell(__u64 kind, const void *data, size_t size)
{
	struct iovec parts[] = {{&kind, sizeof(kind)}, {(void *)data, size}};
	struct msghdr m = {.msg_iov = parts, .msg_iovlen = 2};

	for (int i = count; i > 0; i--)
		if (sendmsg(at[i].fd, &m, MSG_DONTWAIT | MSG_NOSIGNAL) < 0) {
			close(at[i].fd);
			at[i] = at[count--];
		}
}

static int name(void *unused, void *data, size_t size)
{
	struct said *s = data;

	(void)unused;
	if (size >= sizeof(*s) && s->size <= SAID)
		tell(NAMES, s, sizeof(*s) - SAID + s->size);
	return 0;
}

/* Collect the sockets that were made or closed since the last look, to tell of them all at once. */
static struct made fresh[AT_ONCE];
static int births;

static void tell_births(void)
{
	if (births)
		tell(MADE, fresh, births * sizeof(fresh[0]));
	births = 0;
}

static int birth(void *unused, void *data, size_t size)
{
	(void)unused;
	if (size >= sizeof(fresh[0]))
		fresh[births++] = *(struct made *)data;
	if (births == AT_ONCE)
		tell_births();
	return 0;
}

static void welcome(void)
{
	int fd = accept4(LISTEN, NULL, NULL, SOCK_CLOEXEC | SOCK_NONBLOCK), room = ROOM;

	if (fd < 0)
		return;
	if (count == MOST) {
		close(fd);
		return;
	}
	if (setsockopt(fd, SOL_SOCKET, SO_SNDBUFFORCE, &room, sizeof(room)))
		die("cannot set the buffer");
	at[++count] = (struct pollfd){.fd = fd, .events = POLLIN};
}

/* Take what was counted since the last time. */
static void drain(int flows)
{
	static struct { struct flow f; struct count c; } both[AT_ONCE];
	static struct flow keys[AT_ONCE];
	static struct count values[AT_ONCE];
	__u32 place, *from = NULL, n;
	int error;

	do {
		n = AT_ONCE;
		error = bpf_map_lookup_and_delete_batch(flows, from, &place, keys, values, &n, NULL);
		if (error && errno != ENOENT)
			die("cannot read the counters");
		for (__u32 i = 0; i < n; i++) {
			both[i].f = keys[i];
			both[i].c = values[i];
		}
		if (n)
			tell(FLOWS, both, n * sizeof(both[0]));
		from = &place;
	} while (!error);
}

int main(int argc, char **argv)
{
	const char *kernel_part = argc > 1 ? argv[1] : "/usr/lib/valcon-apps/traffic.bpf.o";
	const char *group = argc > 2 ? argv[2] : "/sys/fs/cgroup";
	struct bpf_object *o;
	struct bpf_program *p;
	struct ring_buffer *names, *made;
	libbpf_print_fn_t print;
	int cgroup, flows, missed, looks = 0;
	long long last, next;

	if (!getenv("LISTEN_FDS") || strcmp(getenv("LISTEN_FDS"), "1")) {
		fputs("valcon-traffic is started by systemd, when Valcon Monitor needs it\n", stderr);
		return 2;
	}
	fcntl(LISTEN, F_SETFL, O_NONBLOCK);
	print = libbpf_set_print(NULL);
	o = load(kernel_part, 1);
	libbpf_set_print(print);
	if (!o)
		o = load(kernel_part, 0);
	if (!o)
		die("cannot load the counter");
	cgroup = open(group, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
	if (cgroup < 0)
		die(group);
	bpf_object__for_each_program(p, o)
		if (!bpf_program__attach_cgroup(p, cgroup))
			die("cannot attach the counter");
	flows = bpf_object__find_map_fd_by_name(o, "flows");
	missed = bpf_object__find_map_fd_by_name(o, "missed");
	names = ring_buffer__new(bpf_object__find_map_fd_by_name(o, "names"), name, NULL, NULL);
	made = ring_buffer__new(bpf_object__find_map_fd_by_name(o, "births"), birth, NULL, NULL);
	if (flows < 0 || missed < 0 || !names || !made)
		die("cannot open the counters");

	at[0] = (struct pollfd){.fd = LISTEN, .events = POLLIN};
	last = now();
	next = last + LOOK;
	do {
		long long wait = (next - now()) / 1000000 + 1;

		at[1 + count] = (struct pollfd){.fd = ring_buffer__epoll_fd(made), .events = POLLIN};
		if (poll(at, 2 + count, wait > 0 ? wait : 0) < 0) {
			if (errno != EINTR)
				die("cannot wait");
			continue;
		}
		if (at[1 + count].revents) {
			ring_buffer__consume(made);
			tell_births();
		}
		for (int i = count; i > 0; i--) {
			char ignored[64];

			if (at[i].revents && recv(at[i].fd, ignored, sizeof(ignored), MSG_DONTWAIT) <= 0) {
				close(at[i].fd);
				at[i] = at[count--];
			}
		}
		if (at[0].revents)
			welcome();
		if (now() >= next) {
			ring_buffer__consume(names);
			drain(flows);
			if (++looks == LOOKS) {
				struct { __u64 passed, missed; } tick = {0};
				__u32 zero = 0;

				bpf_map_lookup_elem(missed, &zero, &tick.missed);
				tick.passed = now() - last;
				last += tick.passed;
				tell(TICK, &tick, sizeof(tick));
				looks = 0;
			}
			next = last + (looks + 1) * LOOK;
		}
	} while (count);
	return 0;
}

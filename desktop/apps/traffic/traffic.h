/* What the counter in the kernel, its loader and Valcon Monitor tell each other. */
#ifndef TRAFFIC_H
#define TRAFFIC_H
#include <linux/types.h>

enum { RECEIVED, SENT };

/* One socket and one address that it talks to. */
struct flow {
	__u64 cookie;		/* the kernel's number for the socket */
	__u64 cgroup;		/* the app or service that made it */
	__u8 remote[16];	/* IPv6, or IPv4 as ::ffff:1.2.3.4 */
	__u16 remote_port, local_port;
	__u32 card;		/* index of the network card */
	__u32 protocol;
	__u32 unused;
};

/* What passed since the last look. */
struct count {
	__u64 bytes[2], packets[2];
	__u32 pid;		/* the process that made the socket, or 0 if it is older than the counter */
	char name[16];		/* and its name, because it can be gone by now */
	__u32 unused;
};

struct owner {
	__u32 pid;
	char name[16];
};

/* A socket that was made just now, while its process is still there to be looked at. */
struct made {
	__u64 cookie;
	__u32 pid, unused;
};

enum { DNS = 1, TLS };
#define SAID 2048

/* The start of a message that names an address: an answer from a name server, or a TLS ClientHello. */
struct said {
	__u64 cookie;
	__u8 remote[16];
	__u32 what, size;
	__u8 data[SAID];
};

/* Messages to the monitor start with one of these numbers in 8 bytes. */
enum { FLOWS = 1, NAMES, TICK, MADE };
#endif

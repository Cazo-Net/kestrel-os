/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Runs in the kernel and counts the bytes of every network socket, for Valcon Monitor.
 * It only looks: its programs always return 1, which lets the packet or the socket through.
 */
#include <linux/bpf.h>
#include <linux/if_ether.h>
#include <linux/in.h>
#include <linux/ip.h>
#include <linux/ipv6.h>
#include <bpf/bpf_endian.h>
#include <bpf/bpf_helpers.h>
#include "traffic.h"

#define PASS 1
#define LOOPBACK 1

char LICENSE[] SEC("license") = "GPL";

const volatile int may_ask_name = 1;	/* the loader sets this to 0 where the kernel refuses */

/* The loader empties this four times a second, so it holds only what is moving now. */
struct {
	__uint(type, BPF_MAP_TYPE_HASH);
	__uint(max_entries, 16384);
	__uint(map_flags, BPF_F_NO_PREALLOC);
	__type(key, struct flow);
	__type(value, struct count);
} flows SEC(".maps");

struct {
	__uint(type, BPF_MAP_TYPE_LRU_HASH);
	__uint(max_entries, 16384);
	__type(key, __u64);
	__type(value, struct owner);
} owners SEC(".maps");

struct {
	__uint(type, BPF_MAP_TYPE_RINGBUF);
	__uint(max_entries, 1024 * 1024);
} names SEC(".maps");

/* The sockets that were made or closed just now. */
struct {
	__uint(type, BPF_MAP_TYPE_RINGBUF);
	__uint(max_entries, 256 * 1024);
} births SEC(".maps");

/* Bytes that found no room in flows. */
struct {
	__uint(type, BPF_MAP_TYPE_ARRAY);
	__uint(max_entries, 1);
	__type(key, __u32);
	__type(value, __u64);
} missed SEC(".maps");

/* Pass on what follows the first bytes of a packet, of which there must be more than at, and no more than most. */
static __always_inline void copy(struct __sk_buff *skb, struct flow *f, int what, int way, __u32 at, __u32 most)
{
	__u32 size = skb->len - at;
	struct said *s;

	if (size > most)
		size = most;
	barrier_var(size);
	/* This changes nothing. It shows the kernel that the size is 1 to SAID even where the processor
	 * guesses the way of a comparison wrong: before Linux 6.17 it loads nothing else. */
	size = ((size - 1) & (SAID - 1)) + 1;
	s = bpf_ringbuf_reserve(&names, sizeof(*s), 0);
	if (!s)
		return;
	s->cookie = f->cookie;
	__builtin_memcpy(s->remote, f->remote, sizeof(s->remote));
	s->what = what;
	s->way = way;
	s->size = size;
	if (bpf_skb_load_bytes(skb, at, s->data, size))
		bpf_ringbuf_discard(s, 0);
	else
		bpf_ringbuf_submit(s, 0);
}

/* Which kind of conversation begins with these six bytes, or 0. */
static __always_inline int greeting(const __u8 *b, int way)
{
	if (b[0] == 22 && b[1] == 3)
		return b[5] == 2 ? TLS_ANSWER : b[5] == 1 && way == SENT ? TLS : 0;
	switch ((__u32)b[0] << 24 | b[1] << 16 | b[2] << 8 | b[3]) {
	case 0x5353482d:	/* SSH- */
		return SSH;
	case 0x47455420:	/* GET, and a space */
	case 0x504f5354:	/* POST */
	case 0x48454144:	/* HEAD */
	case 0x50555420:	/* PUT, and a space */
	case 0x434f4e4e:	/* CONNect */
	case 0x4f505449:	/* OPTIons */
	case 0x44454c45:	/* DELEte */
	case 0x50415443:	/* PATCh */
		return HTTP;
	}
	return 0;
}

/* Programs often ask a name server on this computer, which may encrypt what it asks the internet.
 * Its answers are the only traffic inside this computer that counts here. */
static __always_inline int look_inside(struct __sk_buff *skb, int way)
{
	struct flow f = {};
	struct iphdr ip;
	__u16 port;
	__u32 at;

	if (way != RECEIVED || skb->protocol != bpf_htons(ETH_P_IP) || bpf_skb_load_bytes(skb, 0, &ip, sizeof(ip)) || ip.protocol != IPPROTO_UDP)
		return PASS;
	at = ip.ihl * 4;
	if (!bpf_skb_load_bytes(skb, at, &port, sizeof(port)) && port == bpf_htons(53) && skb->len > at + 8)
		copy(skb, &f, DNS, way, at + 8, SAID);
	return PASS;
}

static __always_inline int look(struct __sk_buff *skb, int way)
{
	__u32 at, segments = skb->gso_segs, bytes = skb->len, zero = 0;
	struct flow f = {};
	struct count *c;
	__u8 head[14] = {};	/* TCP up to its flags, or UDP */

	if (skb->ifindex == LOOPBACK)
		return look_inside(skb, way);
	if (skb->protocol == bpf_htons(ETH_P_IP)) {
		struct iphdr ip;

		if (bpf_skb_load_bytes(skb, 0, &ip, sizeof(ip)))
			return PASS;
		f.remote[10] = f.remote[11] = 0xff;
		__builtin_memcpy(f.remote + 12, way == SENT ? &ip.daddr : &ip.saddr, 4);
		f.protocol = ip.protocol;
		at = ip.ihl * 4;
	} else if (skb->protocol == bpf_htons(ETH_P_IPV6)) {
		struct ipv6hdr ip;

		if (bpf_skb_load_bytes(skb, 0, &ip, sizeof(ip)))
			return PASS;
		__builtin_memcpy(f.remote, way == SENT ? &ip.daddr : &ip.saddr, 16);
		f.protocol = ip.nexthdr;	/* an extension header is rare, and shows as itself */
		at = sizeof(ip);
	} else {
		return PASS;
	}
	f.cookie = bpf_get_socket_cookie(skb);
	f.cgroup = bpf_skb_cgroup_id(skb);
	f.card = skb->ifindex;
	if (f.protocol == IPPROTO_TCP || f.protocol == IPPROTO_UDP) {
		__u16 first, second;

		if (bpf_skb_load_bytes(skb, at, head, f.protocol == IPPROTO_TCP ? 14 : 8))
			return PASS;
		first = head[0] << 8 | head[1];
		second = head[2] << 8 | head[3];
		f.remote_port = way == SENT ? second : first;
		f.local_port = way == SENT ? first : second;
		at += f.protocol == IPPROTO_TCP ? (head[12] >> 4) * 4 : 8;
	}
	if (segments > 1)	/* several packets that the kernel handles as one, with one header */
		bytes += (segments - 1) * at;
	else
		segments = 1;

	c = bpf_map_lookup_elem(&flows, &f);
	if (!c) {
		struct owner *o = bpf_map_lookup_elem(&owners, &f.cookie);
		struct count new = {};

		if (o) {
			new.pid = o->pid;
			__builtin_memcpy(new.name, o->name, sizeof(new.name));
		}
		bpf_map_update_elem(&flows, &f, &new, BPF_NOEXIST);
		c = bpf_map_lookup_elem(&flows, &f);
	}
	if (c) {
		__sync_fetch_and_add(&c->bytes[way], bytes);
		__sync_fetch_and_add(&c->packets[way], segments);
		if (f.protocol == IPPROTO_TCP && way == SENT && skb->len > at)
			c->marks |= SPOKE;
		if (f.protocol == IPPROTO_TCP && way == RECEIVED && (head[13] & 0x12) == 2)	/* SYN without ACK */
			c->marks |= CALLED;
	} else {
		__u64 *m = bpf_map_lookup_elem(&missed, &zero);

		if (m)
			__sync_fetch_and_add(m, bytes);
	}

	if (skb->len <= at + 6 || (f.protocol != IPPROTO_TCP && f.protocol != IPPROTO_UDP))
		return PASS;
	if (way == RECEIVED && f.protocol == IPPROTO_UDP && f.remote_port == 53) {
		copy(skb, &f, DNS, way, at, SAID);
	} else {
		__u8 start[6];

		if (bpf_skb_load_bytes(skb, at, start, sizeof(start)))
			return PASS;
		if (f.protocol == IPPROTO_TCP) {
			int what = greeting(start, way);

			if (what)
				copy(skb, &f, what, way, at, what == SSH ? SSH_LINE : what == HTTP ? A_WORD : SAID);
		} else if (way == SENT && skb->len >= at + 1200 && (start[0] & 0xc0) == 0xc0) {
			__u32 version = (__u32)start[1] << 24 | start[2] << 16 | start[3] << 8 | start[4];

			if (version == 1 || version == 0x6b3343cf)	/* the first packet of QUIC, version 1 or 2 */
				copy(skb, &f, QUIC, way, at, A_WORD);
		}
	}
	return PASS;
}

SEC("cgroup_skb/ingress")
int received(struct __sk_buff *skb)
{
	return look(skb, RECEIVED);
}

SEC("cgroup_skb/egress")
int sent(struct __sk_buff *skb)
{
	return look(skb, SENT);
}

/* Who makes a socket. Later, packets come and go without a process. */
SEC("cgroup/sock_create")
int made(struct bpf_sock *sk)
{
	struct owner o = {.pid = bpf_get_current_pid_tgid() >> 32};
	__u64 cookie = bpf_get_socket_cookie(sk);
	struct made m = {};

	if (may_ask_name)
		bpf_get_current_comm(o.name, sizeof(o.name));
	bpf_map_update_elem(&owners, &cookie, &o, BPF_ANY);
	m.cookie = cookie;
	m.when = bpf_ktime_get_boot_ns();
	m.pid = o.pid;
	bpf_ringbuf_output(&births, &m, sizeof(m), 0);
	return PASS;
}

/* A socket is closed, so that even the shortest connection has an end. */
SEC("cgroup/sock_release")
int closed(struct bpf_sock *sk)
{
	struct made m = {.cookie = bpf_get_socket_cookie(sk), .when = bpf_ktime_get_boot_ns(), .ended = 1};

	bpf_ringbuf_output(&births, &m, sizeof(m), 0);
	return PASS;
}

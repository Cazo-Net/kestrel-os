/* Pretends the sound card hw:0 to ALSA's library. CARD_DRIVER and CARD_PARTS say what Linux would tell about it.
   gcc -shared -fPIC -o card.so pretend_card.c, then LD_PRELOAD=card.so. It has no controls and plays nothing. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sound/asound.h>

static char ours[1024];

int open(const char *path, int flags, ...)
{
	va_list rest;
	va_start(rest, flags);
	int mode = va_arg(rest, int);
	va_end(rest);
	int (*real)(const char *, int, ...) = dlsym(RTLD_NEXT, "open");
	if (strncmp(path, "/dev/snd/", 9))
		return real(path, flags, mode);
	if (strcmp(path, "/dev/snd/controlC0")) {
		errno = ENOENT;
		return -1;
	}
	int fd = real("/dev/null", O_RDWR);
	if (fd >= 0 && fd < (int)sizeof ours)
		ours[fd] = 1;
	return fd;
}
int open64(const char *path, int flags, ...) { return open(path, flags, 0); }
int __open_2(const char *path, int flags) { return open(path, flags, 0); }
int __open64_2(const char *path, int flags) { return open(path, flags, 0); }

int ioctl(int fd, unsigned long what, ...)
{
	static const int devices[] = {0, 1, 2, 4, 10, -1};
	va_list rest;
	va_start(rest, what);
	void *to = va_arg(rest, void *);
	va_end(rest);
	if (fd < 0 || fd >= (int)sizeof ours || !ours[fd])
		return ((int (*)(int, unsigned long, ...))dlsym(RTLD_NEXT, "ioctl"))(fd, what, to);
	if (what == SNDRV_CTL_IOCTL_PVERSION) {
		*(int *)to = SNDRV_CTL_VERSION;
	} else if (what == SNDRV_CTL_IOCTL_CARD_INFO) {
		struct snd_ctl_card_info *card = to;
		memset(card, 0, sizeof *card);
		strcpy((char *)card->id, "pretended");
		snprintf((char *)card->driver, sizeof card->driver, "%s", getenv("CARD_DRIVER"));
		strcpy((char *)card->name, "pretended");
		strcpy((char *)card->longname, "Pretended-Laptop");
		snprintf((char *)card->components, sizeof card->components, " %s", getenv("CARD_PARTS"));
	} else if (what == SNDRV_CTL_IOCTL_ELEM_LIST) {
		((struct snd_ctl_elem_list *)to)->used = ((struct snd_ctl_elem_list *)to)->count = 0;
	} else if (what == SNDRV_CTL_IOCTL_PCM_NEXT_DEVICE) {
		int next = 0;
		while (devices[next] >= 0 && devices[next] <= *(int *)to)
			next++;
		*(int *)to = devices[next];
	} else if (what == SNDRV_CTL_IOCTL_PCM_INFO) {
		struct snd_pcm_info *pcm = to;
		strcpy((char *)pcm->id, pcm->device == 10 ? "DMIC (*)" : "other");
	} else {
		errno = ENOENT;
		return -1;
	}
	return 0;
}

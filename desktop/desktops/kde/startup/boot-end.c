/* End the boot screen once the login screen or the desktop is on the display.
 *
 * Plymouth has to leave the display before a display server starts, and that one needs some seconds
 * for its first picture. Without this program the falcon would stand still for so long. It draws the
 * scene on, on the kernel's own framebuffer, which stays visible until a display server shows
 * something and which nobody has to give up first.
 *
 * scene.h comes from generate.py: the names and places of the pictures in /run/valcon-startup.
 */
#include <dirent.h>
#include <fcntl.h>
#include <glob.h>
#include <linux/fb.h>
#include <png.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

#include "scene.h"

#define PICTURES "/run/valcon-startup/"
#define PATIENCE 120 /* Seconds. Later something is wrong, and the console is more useful. */

struct picture { int x, y, width, height; uint32_t *pixels; };

static int display = -1;
static struct fb_var_screeninfo mode;
static struct fb_fix_screeninfo memory;
static uint8_t *screen; /* What is on the display now. */
static uint8_t *still;  /* The same without the falcon. */
static size_t size;

static double now(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec + t.tv_nsec / 1e9;
}

/* Which framebuffers the graphics driver shows and who made them, as text. Root may ask the kernel. */
static void shown(char *text, size_t length)
{
	glob_t files;
	char line[256];

	*text = 0;
	if (glob("/sys/kernel/debug/dri/*/state", 0, NULL, &files))
		return;
	for (size_t i = 0; i < files.gl_pathc; i++) {
		FILE *file = fopen(files.gl_pathv[i], "r");
		while (file && fgets(line, sizeof line, file))
			if ((!strncmp(line, "\tfb=", 4) || strstr(line, "allocated by")) && strlen(text) + strlen(line) < length)
				strcat(text, line);
		if (file)
			fclose(file);
	}
	globfree(&files);
}

/* Count the files that a pattern names and whose text starts with the given one. */
static int count(const char *pattern, const char *start)
{
	glob_t files;
	char text[64];
	int found = 0;

	if (glob(pattern, 0, NULL, &files))
		return 0;
	for (size_t i = 0; i < files.gl_pathc; i++) {
		FILE *file = fopen(files.gl_pathv[i], "r");
		found += file && fgets(text, sizeof text, file) && !strncmp(text, start, strlen(start));
		if (file)
			fclose(file);
	}
	globfree(&files);
	return found;
}

static int load(struct picture *picture, const char *path)
{
	png_image png = {.version = PNG_IMAGE_VERSION};

	picture->pixels = NULL;
	if (!png_image_begin_read_from_file(&png, path))
		return 0;
	png.format = PNG_FORMAT_BGRA;
	picture->width = png.width;
	picture->height = png.height;
	picture->pixels = malloc(PNG_IMAGE_SIZE(png));
	if (picture->pixels && png_image_finish_read(&png, NULL, picture->pixels, 0, NULL))
		return 1;
	png_image_free(&png);
	free(picture->pixels);
	picture->pixels = NULL;
	return 0;
}

/* Lay a picture over what is in the given memory. Parts outside the display are left out. */
static void lay(const struct picture *picture, uint8_t *onto)
{
	for (int row = 0; row < picture->height; row++) {
		int y = picture->y + row;
		if (y < 0 || y >= (int)mode.yres)
			continue;
		uint8_t *line = onto + (size_t)y * memory.line_length;
		for (int column = 0; column < picture->width; column++) {
			int x = picture->x + column;
			const uint8_t *from = (const uint8_t *)&picture->pixels[(size_t)row * picture->width + column];
			if (x < 0 || x >= (int)mode.xres || !from[3])
				continue;
			for (int c = 0; c < 3; c++)
				line[4 * x + c] = (from[c] * from[3] + line[4 * x + c] * (255 - from[3]) + 127) / 255;
		}
	}
}

/* Copy rows of the screen to the display. One write is one change, so nothing flickers. */
static void put(int from, int to)
{
	if (from < 0)
		from = 0;
	if (to > (int)mode.yres)
		to = mode.yres;
	if (from < to && pwrite(display, screen + (size_t)from * memory.line_length, (size_t)(to - from) * memory.line_length,
				(off_t)from * memory.line_length) < 0)
		perror("/dev/fb0");
}

/* Show the scene as Plymouth left it, now from the kernel's framebuffer. */
static int take_over(int *left, int *top)
{
	const char *paths[] = {PICTURES "radar.png", PICTURES "lit.png", "/usr/share/valcon/startup/name.png"};
	const short *places[] = {radar, lit, name};

	/* With several displays the kernel shows one picture on all of them, at the size of the smallest. */
	if (count("/sys/class/drm/*/status", "connected") > 1)
		return 0;
	/* The text console is on this framebuffer without the kernel option fbcon=map:9. */
	if (count("/sys/class/vtconsole/*/name", "(M) frame buffer"))
		return 0;
	display = open("/dev/fb0", O_RDWR | O_CLOEXEC);
	if (display < 0 || ioctl(display, FBIOGET_VSCREENINFO, &mode) || ioctl(display, FBIOGET_FSCREENINFO, &memory)
	    || mode.bits_per_pixel != 32 || mode.blue.offset || mode.red.offset != 16 || mode.yoffset)
		return 0;
	size = (size_t)memory.line_length * mode.yres;
	screen = calloc(1, size);
	still = calloc(1, size);
	if (!screen || !still)
		return 0;
	*left = (int)mode.xres / 2 - WIDTH / 2;
	*top = (int)mode.yres / 2 - HEIGHT / 2;
	for (int i = 0; i < 3; i++) {
		struct picture part;
		if (!load(&part, paths[i]))
			return 0;
		part.x = *left + places[i][0];
		part.y = *top + places[i][1];
		if (places[i] == name && part.y > (int)mode.yres - NAME_SPACE)
			part.y = mode.yres - NAME_SPACE;
		lay(&part, still);
		lay(&part, screen);
		free(part.pixels);
	}
	put(0, mode.yres);
	return !ioctl(display, FBIOPAN_DISPLAY, &mode); /* Fails when a display server was faster. */
}

int main(void)
{
	char before[1024], after[1024], path[64];
	struct picture falcon = {0};
	double start = now(), looked = 0, wait;
	int left, top, last = -1, from = 0, to = 0, covered = 0;
	int flying = take_over(&left, &top);

	shown(before, sizeof before);
	while (!covered && now() < start + PATIENCE) {
		double begin = now();
		if (begin > looked + .2) {
			looked = begin;
			shown(after, sizeof after);
			covered = flying ? strcmp(before, after) != 0 : !strstr(after, "plymouthd");
		}
		wait = .2;
		if (flying) {
			int number = (begin - start) * PER_SECOND;
			if (number >= FIRST)
				number = FIRST + (number - ARRIVAL) % ROUND;
			snprintf(path, sizeof path, PICTURES "%d.png", number);
			if (number != last && load(&falcon, path)) {
				falcon.x = left + place[number][0];
				falcon.y = top + place[number][1];
				int first = from, end = to;
				from = falcon.y < 0 ? 0 : falcon.y;
				to = falcon.y + falcon.height > (int)mode.yres ? (int)mode.yres : falcon.y + falcon.height;
				if (last < 0 || from < first)
					first = from;
				if (to > end)
					end = to;
				memcpy(screen + (size_t)first * memory.line_length, still + (size_t)first * memory.line_length,
				       (size_t)(end - first) * memory.line_length);
				lay(&falcon, screen);
				free(falcon.pixels);
				put(first, end);
			}
			last = number;
			/* The starting system goes first: at most a quarter of one processor for the falcon. */
			wait = start + (int)((now() - start) * PER_SECOND + 1) / (double)PER_SECOND - now();
			if (wait < 3 * (now() - begin))
				wait = 3 * (now() - begin);
		}
		usleep(wait * 1e6);
	}

	/* The kernel shows this framebuffer again whenever a display server ends. */
	if (flying) {
		free(screen);
		if ((screen = calloc(1, size)))
			put(0, mode.yres);
	}
	/* The option fbcon=map:9 keeps the text console off the screen, also until the shutdown animation.
	   getty@.service.d shows it when someone opens one. Without a desktop it has to come back now. */
	execl("/bin/sh", "sh", "-c", covered ? "plymouth quit --retain-splash; rm -rf /run/valcon-startup"
					     : "plymouth quit; rm -rf /run/valcon-startup; con2fbmap 1 0", NULL);
	return 1;
}

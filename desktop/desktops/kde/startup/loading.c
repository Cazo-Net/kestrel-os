/* The loading screen between login and desktop, in place of KDE's own program for it.
 *
 * It begins with the picture that the login screen ends with, so that both are one. The falcon
 * appears where it was and circles the lit mark, in the boot screen's own pictures.
 *
 * KDE's ksplashqml loads all of Qt Quick for that, exactly when the desktop needs the processor. The
 * screen stays black meanwhile. It still runs, with Splash.qml, when somebody has chosen another
 * loading screen than one of Valcon's.
 *
 * Plasma reports its steps over D-Bus. The last is the seventh, see ksplash/ksplashqml/splashapp.cpp
 * in plasma-workspace. But then Plasma has only loaded the background, and a slow computer draws it
 * much later, and the bars after that. So the KWin script valcon-bar reports each bar that appears,
 * and the loading screen stays until all of them are there and Plasma answers again. Everything that
 * waits for its end leaves the processor to the desktop for as long.
 */
#define _GNU_SOURCE
#include <poll.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <systemd/sd-bus.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>

#include "viewporter.h"
#include "wlr-layer-shell-unstable-v1.h"

#include "picture.h"
#include "scene.h"

#define STEPS 7
#define PLACE "/run/valcon-falcon" /* Where the falcon was last, from boot-end.c. */
#define PATIENCE 120 /* Seconds. After a longer pause the falcon begins anew. */
#define SILENCE 180 /* Seconds without news from Plasma, after which it has failed. */
#define SHARE .25 /* of one processor for the falcon, with the window manager's work for it */
#define REFRESH (1. / 60)

struct box { int left, top, right, bottom; };

struct buffer {
	struct wl_buffer *buffer;
	uint8_t *pixels;
	int busy; /* The compositor still reads it. */
	struct box falcon; /* where it is in this buffer */
};

struct display {
	struct display *next;
	uint32_t id;
	struct wl_output *output;
	int width, height, turned; /* In the display's own points. */
	struct wl_surface *surface;
	struct zwlr_layer_surface_v1 *layer;
	struct wp_viewport *viewport;
	int wide, high; /* The size of the pictures below. */
	uint8_t *still; /* The scene without the falcon. */
	struct buffer buffers[2];
	struct box falcon; /* where the display shows it now */
	struct wl_callback *frame; /* The display hasn't shown the last picture yet. */
};

static struct wl_compositor *compositor;
static struct wl_shm *shared;
static struct wl_seat *seat;
static struct zwlr_layer_shell_v1 *shell;
static struct wp_viewporter *viewporter;
static struct display *displays;
static const char *theme; /* whose colors the pictures have */
static char seen[STEPS][64] = {"initial", "wm"}; /* These two are over when this program can show something. */
static int steps = 2;
static int bars, expected; /* how many bars are there, and how many there will be */
static int answered; /* whether Plasma has finished them */
static double begun, heard, loaded; /* when this program began, when Plasma did a step, and when it did the last */
static double drawn, cost; /* when the last picture was begun, and what one costs */

static double now(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec + t.tv_nsec / 1e9;
}

/* The value of a key in [KSplash], from the first of KDE's folders that has it. */
static void setting(const char *key, char *value, size_t size)
{
	const char *home = getenv("HOME"), *config = getenv("XDG_CONFIG_HOME"), *system = getenv("XDG_CONFIG_DIRS");
	char folders[2048], path[2100], line[512];

	*value = 0;
	snprintf(folders, sizeof folders, "%s%s:%s", config && *config ? config : home ? home : "",
		 config && *config ? "" : "/.config", system && *system ? system : "/etc/xdg");
	for (char *place, *rest = folders; !*value && (place = strsep(&rest, ":"));) {
		snprintf(path, sizeof path, "%s/ksplashrc", place);
		FILE *file = fopen(path, "r");
		int here = 0;
		while (file && fgets(line, sizeof line, file)) {
			line[strcspn(line, "\r\n")] = 0;
			if (*line == '[')
				here = !strcmp(line, "[KSplash]");
			else if (here && !strncmp(line, key, strlen(key)) && line[strlen(key)] == '=')
				snprintf(value, size, "%s", line + strlen(key) + 1);
		}
		if (file)
			fclose(file);
	}
}

static void released(void *data, struct wl_buffer *buffer)
{
	(void)buffer;
	((struct buffer *)data)->busy = 0;
}

static const struct wl_buffer_listener buffer_listener = {released};

static void on_display(void *data, struct wl_callback *frame, uint32_t time)
{
	struct display *display = data;
	/* A part of this was only waiting for the display's next refresh. */
	double took = now() - drawn - REFRESH;

	(void)time;
	wl_callback_destroy(frame);
	display->frame = NULL;
	cost += ((took > 0 ? took : 0) - cost) / 8;
}

static const struct wl_callback_listener frame_listener = {on_display};

/* Show one of the two pictures. Only the given part has changed. */
static void show(struct display *display, struct buffer *buffer, struct box box)
{
	wl_surface_attach(display->surface, buffer->buffer, 0, 0);
	wl_surface_damage_buffer(display->surface, box.left, box.top, box.right - box.left, box.bottom - box.top);
	display->frame = wl_surface_frame(display->surface);
	wl_callback_add_listener(display->frame, &frame_listener, display);
	wl_surface_commit(display->surface);
	buffer->busy = 1;
}

/* Prepare the scene in the size of a display. */
static int prepare(struct display *display)
{
	const char *files[] = {"mark", "name"};
	const short *places[] = {mark, name};
	int wide = display->wide, high = display->high, line = 4 * wide;
	size_t size = (size_t)line * high;

	int file = memfd_create("valcon-loading", MFD_CLOEXEC);
	if (file < 0 || ftruncate(file, 2 * size))
		return 0;
	uint8_t *pixels = mmap(NULL, 2 * size, PROT_READ | PROT_WRITE, MAP_SHARED, file, 0);
	display->still = calloc(1, size);
	if (pixels == MAP_FAILED || !display->still)
		return 0;
	for (int i = 0; i < 2; i++) {
		struct picture part;
		if (!(i == 1 ? load(&part, PIECES "/name.png") : load_pieces(&part, files[i], theme)))
			continue;
		part.x = wide / 2 - WIDTH / 2 + places[i][0];
		part.y = high / 2 - HEIGHT / 2 + places[i][1];
		if (places[i] == name && part.y > high - NAME_SPACE)
			part.y = high - NAME_SPACE;
		lay(&part, display->still, wide, high, line);
		free(part.pixels);
	}
	struct wl_shm_pool *pool = wl_shm_create_pool(shared, file, 2 * size);
	for (int i = 0; i < 2; i++) {
		struct buffer *buffer = &display->buffers[i];
		buffer->pixels = pixels + i * size;
		memcpy(buffer->pixels, display->still, size);
		buffer->buffer = wl_shm_pool_create_buffer(pool, i * size, wide, high, line, WL_SHM_FORMAT_XRGB8888);
		wl_buffer_add_listener(buffer->buffer, &buffer_listener, buffer);
	}
	wl_shm_pool_destroy(pool);
	close(file);
	return 1;
}

static void configured(void *data, struct zwlr_layer_surface_v1 *layer, uint32_t serial, uint32_t width, uint32_t height)
{
	struct display *display = data;

	zwlr_layer_surface_v1_ack_configure(layer, serial);
	if (!width || !height)
		return;
	/* The pictures keep their size, whatever scale the desktop uses. */
	wp_viewport_set_destination(display->viewport, width, height);
	if (!display->still) {
		display->wide = display->turned ? display->height : display->width;
		display->high = display->turned ? display->width : display->height;
		if (!display->wide || !display->high || !prepare(display))
			exit(1);
		drawn = now();
		show(display, &display->buffers[0], (struct box){0, 0, display->wide, display->high});
	} else {
		wl_surface_commit(display->surface);
	}
}

static void removed(struct display *display)
{
	for (struct display **link = &displays; *link; link = &(*link)->next)
		if (*link == display) {
			*link = display->next;
			break;
		}
	if (display->frame)
		wl_callback_destroy(display->frame);
	if (display->layer)
		zwlr_layer_surface_v1_destroy(display->layer);
	if (display->viewport)
		wp_viewport_destroy(display->viewport);
	if (display->surface)
		wl_surface_destroy(display->surface);
	/* The rest is gone when this program ends, which is soon. */
}

static void closed(void *data, struct zwlr_layer_surface_v1 *layer)
{
	(void)layer;
	removed(data);
}

static const struct zwlr_layer_surface_v1_listener layer_listener = {configured, closed};

static void cover(struct display *display)
{
	if (display->surface)
		return;
	display->surface = wl_compositor_create_surface(compositor);
	display->viewport = wp_viewporter_get_viewport(viewporter, display->surface);
	/* KWin knows this name and leaves such a window out of its effects. */
	display->layer = zwlr_layer_shell_v1_get_layer_surface(shell, display->surface, display->output,
							       ZWLR_LAYER_SHELL_V1_LAYER_OVERLAY, "ksplashqml");
	zwlr_layer_surface_v1_add_listener(display->layer, &layer_listener, display);
	zwlr_layer_surface_v1_set_anchor(display->layer, 15); /* all four edges */
	zwlr_layer_surface_v1_set_exclusive_zone(display->layer, -1);
	zwlr_layer_surface_v1_set_keyboard_interactivity(display->layer, 1); /* What is typed now goes nowhere. */
	wl_surface_commit(display->surface);
}

static void geometry(void *data, struct wl_output *output, int32_t x, int32_t y, int32_t width, int32_t height,
		     int32_t subpixel, const char *make, const char *model, int32_t transform)
{
	(void)output, (void)x, (void)y, (void)width, (void)height, (void)subpixel, (void)make, (void)model;
	((struct display *)data)->turned = transform & 1;
}

static void mode(void *data, struct wl_output *output, uint32_t flags, int32_t width, int32_t height, int32_t refresh)
{
	struct display *display = data;

	(void)output, (void)refresh;
	if (flags & WL_OUTPUT_MODE_CURRENT) {
		display->width = width;
		display->height = height;
	}
}

static void output_done(void *data, struct wl_output *output)
{
	(void)output;
	cover(data);
}

static void output_scale(void *data, struct wl_output *output, int32_t scale)
{
	(void)data, (void)output, (void)scale;
}

static const struct wl_output_listener output_listener = {.geometry = geometry, .mode = mode, .done = output_done,
							  .scale = output_scale};

/* No pointer over the loading screen. */
static void entered(void *data, struct wl_pointer *pointer, uint32_t serial, struct wl_surface *surface, wl_fixed_t x, wl_fixed_t y)
{
	(void)data, (void)surface, (void)x, (void)y;
	wl_pointer_set_cursor(pointer, serial, NULL, 0, 0);
}
static void left(void *a, struct wl_pointer *b, uint32_t c, struct wl_surface *d) { (void)a, (void)b, (void)c, (void)d; }
static void moved(void *a, struct wl_pointer *b, uint32_t c, wl_fixed_t d, wl_fixed_t e) { (void)a, (void)b, (void)c, (void)d, (void)e; }
static void pressed(void *a, struct wl_pointer *b, uint32_t c, uint32_t d, uint32_t e, uint32_t f) { (void)a, (void)b, (void)c, (void)d, (void)e, (void)f; }
static void turned(void *a, struct wl_pointer *b, uint32_t c, uint32_t d, wl_fixed_t e) { (void)a, (void)b, (void)c, (void)d, (void)e; }

static const struct wl_pointer_listener pointer_listener = {.enter = entered, .leave = left, .motion = moved,
							    .button = pressed, .axis = turned};

static void able(void *data, struct wl_seat *from, uint32_t what)
{
	static struct wl_pointer *pointer;

	(void)data;
	if (pointer || !(what & WL_SEAT_CAPABILITY_POINTER))
		return;
	pointer = wl_seat_get_pointer(from);
	wl_pointer_add_listener(pointer, &pointer_listener, NULL);
}

static const struct wl_seat_listener seat_listener = {.capabilities = able};

static void appeared(void *data, struct wl_registry *registry, uint32_t id, const char *what, uint32_t version)
{
	(void)data;
	if (!strcmp(what, "wl_compositor") && version >= 4) {
		compositor = wl_registry_bind(registry, id, &wl_compositor_interface, 4);
	} else if (!strcmp(what, "wl_shm")) {
		shared = wl_registry_bind(registry, id, &wl_shm_interface, 1);
	} else if (!strcmp(what, "wl_seat") && !seat) {
		seat = wl_registry_bind(registry, id, &wl_seat_interface, 1);
		wl_seat_add_listener(seat, &seat_listener, NULL);
	} else if (!strcmp(what, "zwlr_layer_shell_v1")) {
		shell = wl_registry_bind(registry, id, &zwlr_layer_shell_v1_interface, 1);
	} else if (!strcmp(what, "wp_viewporter")) {
		viewporter = wl_registry_bind(registry, id, &wp_viewporter_interface, 1);
	} else if (!strcmp(what, "wl_output") && version >= 2) {
		struct display *display = calloc(1, sizeof *display);
		if (!display)
			return;
		display->id = id;
		display->output = wl_registry_bind(registry, id, &wl_output_interface, 2);
		display->next = displays;
		displays = display;
		wl_output_add_listener(display->output, &output_listener, display);
	}
}

static void disappeared(void *data, struct wl_registry *registry, uint32_t id)
{
	(void)data, (void)registry;
	for (struct display *display = displays; display; display = display->next)
		if (display->id == id) {
			removed(display);
			return;
		}
}

static const struct wl_registry_listener registry_listener = {appeared, disappeared};

/* Plasma has done one more step. Some are reported twice. */
static int step(sd_bus_message *message, void *data, sd_bus_error *error)
{
	const char *what;

	(void)data;
	if (sd_bus_message_read(message, "s", &what) < 0)
		return sd_bus_error_set_const(error, SD_BUS_ERROR_INVALID_ARGS, "A text was expected.");
	heard = now();
	if (!strcmp(what, "bar")) {
		bars++;
		return sd_bus_reply_method_return(message, "");
	}
	for (int i = 0; i < steps; i++)
		if (!strcmp(seen[i], what))
			return sd_bus_reply_method_return(message, "");
	if (steps < STEPS)
		snprintf(seen[steps++], sizeof *seen, "%s", what);
	if (steps == STEPS && !loaded)
		loaded = now();
	return sd_bus_reply_method_return(message, "");
}

static const sd_bus_vtable methods[] = {
	SD_BUS_VTABLE_START(0),
	SD_BUS_METHOD("setStage", "s", "", step, SD_BUS_VTABLE_UNPRIVILEGED),
	SD_BUS_VTABLE_END,
};

/* Draw one of the falcon's pictures. Those of the round stay in memory, because they come again. */
static void fly(int number)
{
	static struct picture pictures[FIRST + ROUND];
	struct picture *falcon = &pictures[number];
	char file[16];

	snprintf(file, sizeof file, "%d", number);
	if (!falcon->pixels && !load_pieces(falcon, file, theme))
		return;
	for (struct display *display = displays; display; display = display->next) {
		int wide = display->wide, high = display->high, line = 4 * wide;
		struct buffer *buffer = &display->buffers[display->buffers[0].busy];
		struct box *old = &buffer->falcon, *shown = &display->falcon;
		if (!display->still || buffer->busy)
			continue;
		for (int y = old->top; y < old->bottom; y++) {
			size_t at = (size_t)y * line + 4 * old->left;
			memcpy(buffer->pixels + at, display->still + at, 4 * (old->right - old->left));
		}
		falcon->x = wide / 2 - WIDTH / 2 + place[number][0];
		falcon->y = high / 2 - HEIGHT / 2 + place[number][1];
		lay(falcon, buffer->pixels, wide, high, line);
		struct box box = {falcon->x, falcon->y, falcon->x + falcon->width, falcon->y + falcon->height};
		box.left = box.left < 0 ? 0 : box.left;
		box.top = box.top < 0 ? 0 : box.top;
		box.right = box.right > wide ? wide : box.right;
		box.bottom = box.bottom > high ? high : box.bottom;
		if (box.left >= box.right || box.top >= box.bottom)
			box = (struct box){0};
		*old = box;
		/* What changes is the falcon's new place and the one that the display shows now. */
		if (shown->right > shown->left) {
			box.left = shown->left < box.left ? shown->left : box.left;
			box.top = shown->top < box.top ? shown->top : box.top;
			box.right = shown->right > box.right ? shown->right : box.right;
			box.bottom = shown->bottom > box.bottom ? shown->bottom : box.bottom;
		}
		*shown = *old;
		show(display, buffer, box);
	}
}

/* Whether every display has shown the last picture. */
static int all_shown(void)
{
	for (struct display *display = displays; display; display = display->next)
		if (display->frame)
			return 0;
	return 1;
}

/* The next picture of the round. */
static int after(int number, int step)
{
	return FIRST + (number - FIRST + step) % ROUND;
}

/* Where the falcon is, if it has flown on since the login screen. */
static int flight_before(void)
{
	double when;
	int number;
	FILE *file = fopen(PLACE, "r");

	if (!file)
		return FIRST;
	if (fscanf(file, "%d %lf", &number, &when) != 2 || number < FIRST || number >= FIRST + ROUND || now() < when
	    || now() > when + PATIENCE)
		number = FIRST;
	else
		number = after(number, (now() - when) * PER_SECOND);
	fclose(file);
	return number;
}

/* Whether the loading screen is one of Valcon's, so that this program knows its picture. */
static int ours(void)
{
	static char name[128];

	setting("Theme", name, sizeof name);
	theme = name + 19;
	return !strncmp(name, "com.cazonet.valcon.", 19);
}

/* How many bars Plasma's settings have for the connected displays. */
static int count_bars(void)
{
	const char *home = getenv("HOME"), *config = getenv("XDG_CONFIG_HOME");
	char path[2100], line[512];
	int all = 0, screens = 0, screen = 0, panel = 0;

	for (struct display *display = displays; display; display = display->next)
		screens++;
	snprintf(path, sizeof path, "%s%s/plasma-org.kde.plasma.desktop-appletsrc",
		 config && *config ? config : home ? home : "", config && *config ? "" : "/.config");
	FILE *file = fopen(path, "r");
	if (!file)
		return 2; /* The first login: Valcon's own top bar and dock. */
	while (fgets(line, sizeof line, file)) {
		if (*line == '[') {
			all += panel && screen >= 0 && screen < screens;
			panel = screen = 0;
		}
		sscanf(line, "lastScreen=%d", &screen);
		panel |= !strcmp(line, "plugin=org.kde.panel\n");
	}
	fclose(file);
	return all + (panel && screen >= 0 && screen < screens);
}

static int answer(sd_bus_message *message, void *data, sd_bus_error *error)
{
	(void)message;
	(void)data;
	(void)error;
	return answered = 1;
}

/* Whether the desktop is on the screen. Plasma answers when it has nothing more to do for its bars.
   One may be missing after all. How long the desktop took to load shows how long this computer may
   need for drawing it. */
static int ready(sd_bus *bus)
{
	static int asked;

	if (steps < STEPS)
		return 0;
	if (!asked && bars >= expected)
		asked = sd_bus_call_method_async(bus, NULL, "org.kde.plasmashell", "/PlasmaShell", "org.freedesktop.DBus.Properties",
						 "Get", answer, NULL, "ss", "org.kde.PlasmaShell", "editMode") >= 0;
	return answered || now() > loaded + 1.5 * (loaded - begun);
}

/* Whether Plasma has failed. A computer that was slow until now may stay so. */
static int hopeless(void)
{
	double silence = now() - heard, before = heard - begun;

	return silence > SILENCE && silence > 2 * before;
}

int main(void)
{
	char engine[32];
	sd_bus *bus = NULL;

	begun = heard = now();
	setting("Engine", engine, sizeof engine);
	if (*engine && strcmp(engine, "KSplashQML"))
		return 0; /* turned off */

	/* Other parts wait for the end of the loading screen by the name of KDE's program. */
	prctl(PR_SET_NAME, "ksplashqml");
	int known = ours();
	struct wl_display *server = known ? wl_display_connect(NULL) : NULL;
	if (server) {
		wl_registry_add_listener(wl_display_get_registry(server), &registry_listener, NULL);
		wl_display_roundtrip(server);
	}
	if (!server || !compositor || !shared || !shell || !viewporter) {
		/* Splash.qml needs the pictures as files. */
		if (known && system("/usr/libexec/valcon-startup-pictures \"$XDG_RUNTIME_DIR/valcon-startup\""))
			fprintf(stderr, "The pictures can't be put together.\n");
		execl("/usr/bin/ksplashqml", "ksplashqml", NULL);
		return 1;
	}
	if (sd_bus_open_user(&bus) < 0 || sd_bus_add_object_vtable(bus, NULL, "/KSplash", "org.kde.KSplash", methods, NULL) < 0
	    || sd_bus_request_name(bus, "com.cazonet.valcon.Loading", 0) < 0 || sd_bus_request_name(bus, "org.kde.KSplash", 0) < 0)
		return 1;

	const double tick = 1. / PER_SECOND;
	double due = now();
	int number = flight_before(), step = 1;
	expected = count_bars();
	while (!ready(bus) && !hopeless()) {
		int done;
		while ((done = sd_bus_process(bus, NULL)) > 0)
			;
		if (done < 0 || wl_display_dispatch_pending(server) < 0)
			return 1;
		double begin = now(), wait = due - begin;
		/* A display that is off shows nothing for a long time. */
		if (wait <= 0 && (all_shown() || begin > drawn + 1)) {
			drawn = begin;
			fly(number);
			/* All steps are alike, because the eye sees an uneven one as a stutter. The desktop goes
			   first: a slow computer takes longer steps, so that the falcon keeps to its share. */
			double needed = cost / (SHARE * tick);
			if (needed > step || needed < .8 * (step - 1))
				step = needed + 1;
			if (step > PER_SECOND / 4)
				step = PER_SECOND / 4;
			number = after(number, step);
			due += tick * step;
			if (due < begin || due > begin + 1)
				due = begin + tick * step;
			wait = due - now();
		}
		if (wl_display_flush(server) < 0)
			return 1;
		struct pollfd files[] = {{wl_display_get_fd(server), POLLIN, 0}, {sd_bus_get_fd(bus), sd_bus_get_events(bus), 0}};
		/* Without anything due, a picture that has just been shown wakes this up. */
		if (poll(files, 2, wait > 0 ? wait * 1000 + 1 : 100) > 0 && files[0].revents && wl_display_dispatch(server) < 0)
			return 1;
	}
	if (!answered)
		fprintf(stderr, "Only %d of %d bars came in time.\n", bars, expected);
	return 0;
}

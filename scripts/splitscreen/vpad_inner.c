/* The test pads, inside gk: preloaded into the test game only, so no other program sees a controller come or go (uinput
   pads disturb a game the owner plays). Follows the command file $VPAD_CMDS (one command per line):
     add <A|B>, remove <A|B>, b <A|B> <SDL_GamepadButton> <0|1>, a <A|B> <SDL_GamepadAxis> <-32768..32767>
   SDL is linked into gk: its functions are found by the offsets in $VPAD_SYMS (from nm, in the order of the calls below).
   Written with AI assistance (AI-assisted). */
#define _GNU_SOURCE
#include <SDL3/SDL_gamepad.h>
#include <SDL3/SDL_init.h>
#include <SDL3/SDL_joystick.h>
#include <link.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int first_module(struct dl_phdr_info* info, size_t size, void* base) {
  *(unsigned long*)base = info->dlpi_addr; /* the executable comes first */
  return 1;
}

static void* run(void* arg) {
  unsigned long base = 0, off[7] = {0};
  const char* s = getenv("VPAD_SYMS");
  const char* product = getenv("VPAD_PRODUCT");
  FILE* f = fopen(getenv("VPAD_CMDS"), "r");
  dl_iterate_phdr(first_module, &base);
  if (!f || !s || !product ||
      sscanf(s, "%lx,%lx,%lx,%lx,%lx,%lx,%lx", off, off + 1, off + 2, off + 3, off + 4, off + 5, off + 6) != 7) {
    fprintf(stderr, "[vpad] no command file or symbols: no test pads\n");
    return NULL;
  }
  __typeof__(SDL_WasInit)* was_init = (void*)(base + off[0]);
  __typeof__(SDL_AttachVirtualJoystick)* attach = (void*)(base + off[1]);
  __typeof__(SDL_DetachVirtualJoystick)* detach = (void*)(base + off[2]);
  __typeof__(SDL_OpenJoystick)* open_joy = (void*)(base + off[3]);
  __typeof__(SDL_CloseJoystick)* close_joy = (void*)(base + off[4]);
  __typeof__(SDL_SetJoystickVirtualButton)* set_button = (void*)(base + off[5]);
  __typeof__(SDL_SetJoystickVirtualAxis)* set_axis = (void*)(base + off[6]);
  while (!(was_init(SDL_INIT_GAMEPAD) & SDL_INIT_GAMEPAD)) usleep(10000);
  usleep(500000); /* the game reads its controller database right after */

  SDL_JoystickID id[2] = {0, 0};
  SDL_Joystick* joy[2] = {NULL, NULL};
  char line[128], cmd[16], name;
  for (;;) {
    long at = ftell(f);
    if (!fgets(line, sizeof line, f) || !strchr(line, '\n')) { /* nothing new, or half a line */
      clearerr(f);
      fseek(f, at, SEEK_SET);
      usleep(1000);
      continue;
    }
    int n = 0, v = 0;
    if (sscanf(line, "%15s %c %d %d", cmd, &name, &n, &v) < 2 || (name != 'A' && name != 'B')) continue;
    int p = name - 'A';
    if (!strcmp(cmd, "add") && !joy[p]) {
      SDL_VirtualJoystickDesc d;
      SDL_INIT_INTERFACE(&d);
      d.type = SDL_JOYSTICK_TYPE_GAMEPAD;
      d.vendor_id = 0x045e;
      d.product_id = (Uint16)strtol(product, NULL, 16);
      d.naxes = SDL_GAMEPAD_AXIS_COUNT;
      d.nbuttons = SDL_GAMEPAD_BUTTON_DPAD_RIGHT + 1;
      d.name = "Microsoft X-Box pad";
      id[p] = attach(&d);
      joy[p] = id[p] ? open_joy(id[p]) : NULL;
      fprintf(stderr, "[vpad] pad %c %s\n", name, joy[p] ? "attached" : "FAILED to attach");
    } else if (!strcmp(cmd, "remove") && joy[p]) {
      close_joy(joy[p]);
      detach(id[p]);
      joy[p] = NULL;
    } else if (!strcmp(cmd, "b") && joy[p]) {
      set_button(joy[p], n, v != 0);
    } else if (!strcmp(cmd, "a") && joy[p]) {
      set_axis(joy[p], n, (Sint16)v);
    }
  }
}

__attribute__((constructor)) static void start(void) {
  pthread_t t;
  unsetenv("LD_PRELOAD"); /* only gk itself, not what it starts */
  if (getenv("VPAD_CMDS") && !pthread_create(&t, NULL, run, NULL)) pthread_detach(t);
}

#include <atomic>
#include <thread>

#include "common/util/FileUtil.h"

#include "SDL3/SDL.h"
#include "game/system/hid/input_manager.h"
#include "gtest/gtest.h"

// The game thread reads the pads all the time, also while the graphics thread rebuilds the
// controller list (co-op turned off, a pad plugged in or out). This used to crash the game.
TEST(CoopInput, GameThreadReadsDuringRebuild) {
  // never the user's settings or pads
  const auto config = fs::temp_directory_path() / "opengoal-test-input-manager";
  file_util::override_user_config_dir(config, true);
  SDL_SetHint(SDL_HINT_GAMECONTROLLER_IGNORE_DEVICES_EXCEPT, "0x045e/0x028e");
  ASSERT_TRUE(SDL_InitSubSystem(SDL_INIT_GAMEPAD)) << SDL_GetError();
  const auto attach = [] {
    SDL_VirtualJoystickDesc desc;
    SDL_INIT_INTERFACE(&desc);
    desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
    desc.vendor_id = 0x045e;
    desc.product_id = 0x028e;
    desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
    desc.nbuttons = SDL_GAMEPAD_BUTTON_DPAD_RIGHT + 1;
    desc.name = "test pad";
    return SDL_AttachVirtualJoystick(&desc);
  };
  const SDL_JoystickID pads[] = {attach(), attach()};
  ASSERT_TRUE(pads[0] && pads[1]) << SDL_GetError();

  {
    InputManager input(nullptr);
    ASSERT_GE(input.get_num_controllers(), 2);
    std::atomic<int> frames = 0;
    std::atomic<bool> done = false;

    std::thread game_thread([&] {
      const auto read_for_two_frames = [&] {
        const int start = frames;
        while (frames < start + 2) {
          for (int port = 0; port < 2; port++) {
            input.coop_port_connected(port);
            input.get_current_data(port);
            if (input.controller_has_rumble(port)) {
              input.enqueue_update_rumble(port, 0, 0);
            }
            input.controller_has_led(port);
            input.controller_has_pressure_sensitivity_support(port);
            input.controller_has_trigger_effect_support(port);
            input.get_controller_index(port);
            input.get_current_bind(port, InputDeviceType::CONTROLLER, true, PadData::CROSS, false);
          }
          for (int i = 0; i < input.get_num_controllers(); i++) {
            input.get_controller_name(i);
          }
        }
      };
      for (int i = 0; i < 1000; i++) {
        input.coop_set_enabled(true);
        read_for_two_frames();
        input.coop_set_enabled(false);
        // the menu: choose a controller while the list is being rebuilt
        input.set_controller_for_port(i % 2, 0);
        input.enable_keyboard(false);
        read_for_two_frames();
      }
      done = true;
    });

    // the graphics thread's part of a frame; a third pad comes and goes
    SDL_JoystickID third = 0;
    while (!done) {
      if (frames % 40 == 0) {
        if (third) {
          SDL_DetachVirtualJoystick(third);
          third = 0;
        } else {
          third = attach();
        }
      }
      SDL_Event event;
      while (SDL_PollEvent(&event)) {
        input.process_sdl_event(event);
      }
      input.process_ee_events();
      frames++;
    }
    game_thread.join();
    if (third) {
      SDL_DetachVirtualJoystick(third);
    }
    EXPECT_FALSE(input.coop_enabled());
    EXPECT_GE(input.get_num_controllers(), 2);
  }

  for (const auto pad : pads) {
    SDL_DetachVirtualJoystick(pad);
  }
  SDL_QuitSubSystem(SDL_INIT_GAMEPAD);
  file_util::override_user_config_dir("", true);
  fs::remove_all(config);
}

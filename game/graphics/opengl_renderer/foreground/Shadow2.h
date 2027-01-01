#pragma once

#include "common/math/Vector.h"

#include "game/graphics/opengl_renderer/BucketRenderer.h"

class Shadow2 : public BucketRenderer {
 public:
  static constexpr int kMaxVerts = 8192 * 3 * 2;
  static constexpr int kMaxInds = kMaxVerts;
  Shadow2(const std::string& name, int my_id);
  ~Shadow2();
  void render(DmaFollower& dma, SharedRenderState* render_state, ScopedProfilerNode& prof) override;
  void draw_debug_window() override;
  void init_shaders(ShaderLibrary& shaders) override;

 private:
  struct ShadowVu1Constants {
    math::Vector4f hmgescale;
    math::Vector4f invhscale;
    math::Vector4f texoffset;
    math::Vector4f texscale;
    math::Vector4f hvdfoff;
    math::Vector4f fog;
    math::Vector4f clrs[2];
  };
  static_assert(sizeof(ShadowVu1Constants) == 128);

  struct MysteryData {
    u8 data[4 * 16];
  };

  struct CameraMatrix {
    math::Vector4f v[4];
  };

  struct FrameConstants {
    ShadowVu1Constants constants;  // 880, 0x370
    MysteryData mystery;           // 940, 0x3ac
    CameraMatrix camera;           // 0
  };

  static constexpr int kTopVertexDataAddr = 4;
  static constexpr int kBottomVertexDataAddr = 174;
  static constexpr int kCapIndexDataAddr = 344;
  static constexpr int kWallIndexDataAddr = 600;

  struct ShadowVertex {
    math::Vector3f pos;
    u32 pad = 0;
  };
  static_assert(sizeof(ShadowVertex) == 16);

  struct {
    GLuint vertex_buffer;
    GLuint index_buffer[2];
    GLuint vao;
    struct {
      GLuint hvdf_offset;
      GLuint perspective[4];
      GLuint fog;
      GLuint color;
      GLuint clear_mode;
    } uniforms;
  } m_ogl;

  std::vector<ShadowVertex> m_vertex_buffer;
  std::vector<u32> m_front_index_buffer;
  std::vector<u32> m_back_index_buffer;
  size_t m_vertex_buffer_used = 0;
  size_t m_front_index_buffer_used = 0;
  size_t m_back_index_buffer_used = 0;
  bool m_debug_draw_volume = false;
  // why the current bucket is not drawn, nullptr if it is
  const char* m_drop_reason = nullptr;
  u64 m_next_drop_report = 0;
  u32 m_unreported_drops = 0;

  void reset_buffers();
  bool drop(const char* reason);
  void report_drop(const SharedRenderState* render_state);
  bool add_cap_tris(const u8* byte_data, const DmaTransfer& verts, bool flip);
  bool add_wall_quads(const u8* byte_data, const DmaTransfer& top, const DmaTransfer& bottom);
  bool add_flippable_tris(const u8* byte_data, const DmaTransfer& verts, bool flip);
  ShadowVertex* alloc_verts(size_t n);
  u32* alloc_inds(size_t n, bool back);
  void draw_buffers(SharedRenderState* render_state,
                    ScopedProfilerNode& prof,
                    const FrameConstants& constants);
  u8 m_color[4] = {0, 0, 0, 0};
};

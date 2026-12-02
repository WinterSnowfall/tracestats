#!/usr/bin/env python3
'''
@author: Winter Snowfall
@version: 2.15
@date: 30/11/2026
'''

import os
import json
import logging
import argparse
import subprocess
import queue
import threading
import signal
import shutil
# uncomment for debugging purposes only
#import traceback

try:
    from traceappnames import TraceAppNames
    TRACEAPPNAMES_IS_IMPORTED = True
except ImportError:
    TRACEAPPNAMES_IS_IMPORTED = False

# logging configuration block
LOGGER_FORMAT = '%(asctime)s %(levelname)s >>> %(message)s'
# logging level for other modules
logging.basicConfig(format=LOGGER_FORMAT, level=logging.ERROR)
logger = logging.getLogger(__name__)
# logging level defaults to INFO
logger.setLevel(logging.INFO) # DEBUG, INFO, WARNING, ERROR, CRITICAL

# constants
TRACE_PARSE_CHUNK_CALLS = 100000
TRACE_PARSE_QUEUE_SIZE = 10
TRACE_LOGGING_CHUNK_CALLS = 10000000
JSON_BASE_KEY = 'tracestats'
JSON_EXPORT_FOLDER_NAME = 'export'
JSON_EXPORT_DEFAULT_FILE_NAME = 'tracestats.json'
SHADER_DUMPS_FOLDER_NAME = 'dumps'
SHADER_DUMPS_CALL_CHUNK_SIZE = 10000

# D3D or common stats
STATS_API_CALLS = 1
STATS_VENDOR_HACK_CHECKS = 2
STATS_DEVICE_TYPES = 3
STATS_BEHAVIOR_FLAGS = 4
STATS_PRESENT_PARAMETERS = 5
STATS_PRESENT_PARAMETER_FLAGS = 6
STATS_RENDER_STATES = 7
STATS_TEXTURE_STAGE_TYPES = 8
STATS_TEXTURE_STAGE_STATES = 9
STATS_QUERY_TYPES = 10
STATS_LOCK_FLAGS = 11
STATS_SHADER_VERSIONS = 12
STATS_USAGE = 13
STATS_PIXEL_FORMATS = 14
STATS_FORMATS = 15
STATS_VENDOR_HACKS = 16
STATS_POOLS = 17
STATS_PROCESS_VERTICES_FLAGS = 18
STATS_LIGHT_TYPES = 19
STATS_DEVICE_FLAGS = 20
STATS_SWAPCHAIN_PARAMETERS = 21
STATS_SWAPCHAIN_BUFFER_USAGE = 22
STATS_SWAPCHAIN_FLAGS = 23
STATS_FEATURE_LEVELS = 24
STATS_RASTIZER_STATES = 25
STATS_BLEND_STATES = 26
STATS_BIND_FLAGS = 27
STATS_EXECUTE_BUFFER_OPCODES = 28
STATS_COOPERATIVE_LEVEL_FLAGS = 29
STATS_FLIP_FLAGS = 30
STATS_DRAW_FLAGS = 31
STATS_SURFACE_CAPS = 32
STATS_VERTEX_BUFFER_CAPS = 33
STATS_TEXTURE_MAP_MODES = 34
# Glide specific stats
STATS_TMUS = 101
STATS_DEPTH_BUFFER_MODES = 102
STATS_LFB_WRITE_MODES = 103
STATS_BUFFER_TYPES = 104
STATS_HINTS = 105
STATS_VERTEX_LAYOUTS = 106
STATS_COORDINATE_SPACES = 107

STATS_TYPE_DECODE = {# D3D or common stats
                     1:   'api_calls',
                     2:   'vendor_hack_checks',
                     3:   'device_types',
                     4:   'behavior_flags',
                     5:   'present_parameters',
                     6:   'present_parameter_flags',
                     7:   'render_states',
                     8:   'texture_stage_types',
                     9:   'texture_stage_states',
                     10:  'query_types',
                     11:  'lock_flags',
                     12:  'shader_versions',
                     13:  'usage',
                     14:  'pixel_formats',
                     15:  'formats',
                     16:  'vendor_hacks',
                     17:  'pools',
                     18:  'process_vertices_flags',
                     19:  'light_types',
                     20:  'device_flags',
                     21:  'swapchain_parameters',
                     22:  'swapchain_buffer_usage',
                     23:  'swapchain_flags',
                     24:  'feature_levels',
                     25:  'rastizer_states',
                     26:  'blend_states',
                     27:  'bind_flags',
                     28:  'execute_buffer_opcodes',
                     29:  'cooperative_level_flags',
                     30:  'flip_flags',
                     31:  'draw_flags',
                     32:  'surface_caps',
                     33:  'vertex_buffer_caps',
                     34:  'texture_map_modes',
                     # Glide specific stats
                     101: 'tmus',
                     102: 'depth_buffer_modes',
                     103: 'lfb_write_modes',
                     104: 'buffer_types',
                     105: 'hints',
                     106: 'vertex_layouts',
                     107: 'coordinate_spaces'}

TRACE_API_OVERRIDES = {'ff7'        : 'D3D5',   # Creates a D3D3 device first, but queries for a D3D5 device and renders with it
                       'TSM'        : 'D3D9',   # Ignore queries done on a D3D9Ex interface, as it's not used for rendering
                       'wargame_'   : 'D3D9Ex', # Ignore queries done on a plain D3D9 interface, as it's not used for rendering
                       'xrEngine___': 'D3D10',  # Creates a D3D11 device first, but renders using D3D10
                       'RebelGalaxy': 'D3D11'}  # Creates a D3D10 device first, but renders using D3D11

TRACE_NAME_EXCEPTION_LIST = ('gameProject', 'warhogs_', 'Z_XVT__')

# parsing constants
APITRACE_FAKE_CALL_IDENTIFIER = ' // fake'

API_ENTRY_CALL_IDENTIFIER = '::'
API_ENTRY_CALL_DELIMITER = '('
API_ENTRY_GLIDE_IDENTIFIER = 'Glide'
API_ENTRY_VALUE_DELIMITER = ','
SHADER_DUMP_SKIP_IDENTIFIER_D3D8_9 = 'pFunction = NULL'
SHADER_DUMP_SKIP_IDENTIFIER_D3D10_11 = 'pShaderBytecode = NULL'
SHADER_DUMP_SKIP_API_LEVELS = ('D3D3', 'D3D5', 'D3D6', 'D3D7', 'Glide1x', 'Glide2x', 'Glide3x')

API_ENTRY_CALLS = {'IDirect3DDevice7': 'D3D7',
                   'IDirect3DDevice3': 'D3D6',
                   'IDirect3DDevice2': 'D3D5',
                   'IDirect3DDevice': 'D3D3', # ensure D3D3 gets checked last
                   'Direct3DCreate8': 'D3D8',
                   'Direct3DCreate9Ex': 'D3D9Ex', # ensure D3D9Ex gets checked before D3D9
                   'Direct3DCreate9': 'D3D9',
                   'D3D10CreateDeviceAndSwapChain1': 'D3D10',
                   'D3D10CreateDevice1': 'D3D10',
                   'D3D10CreateDeviceAndSwapChain': 'D3D10',
                   'D3D10CreateDevice': 'D3D10',
                   'D3D10CoreCreateDevice': 'D3D10',
                   'D3D11CreateDeviceAndSwapChain': 'D3D11',
                   'D3D11CreateDevice': 'D3D11',
                   'D3D11CoreCreateDevice': 'D3D11',
                   'Glide1X': 'Glide1x',
                   'Glide2X': 'Glide2x',
                   'Glide3X': 'Glide3x'}

API_FAMILY_GLIDE = ('Glide1x', 'Glide2x', 'Glide3x')

API_BASE_CALLS = {**API_ENTRY_CALLS, 'DirectDrawCreateEx': 'DDraw7',
                                     'DirectDrawEnumerateExA': 'DDraw7',
                                     'DirectDrawEnumerateExW': 'DDraw7',
                                     'DirectDrawCreate': 'DDraw',
                                     'DirectDrawEnumerateA': 'DDraw',
                                     'DirectDrawEnumerateW': 'DDraw',
                                     'DirectDrawCreateClipper': 'DDraw',
                                     'DllGetClassObject': 'DDraw', # secondary entry point used by some D3D6/5 applications
                                     'CreateDXGIFactory': 'DXGI',
                                     'CreateDXGIFactory1': 'DXGI',
                                     'CreateDXGIFactory2': 'DXGI'}

# To convert, use: int.from_bytes(b'ATOC', 'little') or:
# (1129272385).to_bytes(4, 'little').decode('ascii')
VENDOR_HACK_VALUES = {'1515406674': 'RESZ',        # This is the FOURCC
                      '2141212672': 'RESZ_ENABLE', # This is the enable value, not the FOURCC
                      '1414745673': 'INST',
                      '827142721' : 'A2M1',
                      '810365505' : 'A2M0',
                      # not actually used in conjunction with render states, but will be checked for support
                      '1112945234': 'R2VB',
                      # undocumented ATI/Nvidia centroid hack (alternate pixel center)
                      '1414415683': 'CENT',
                      # Nvidia fast Z reject hack used by older Source engine builds
                      '1093815368': 'HL2A',
                      # undocumented game-specific hacks ###
                      '826953539' : 'COJ1',                # Call of Juarez
                      '808931924' : 'TR70',                # Tomb Raider: Anniversary / Legend
                      '1162692948': 'TIME',                # TimeShift
                      '1282302283': 'KanL',                # Kane & Lynch (2)
                      ######################################
                      '1129272385': 'ATOC',
                      '1094800211': 'SSAA',
                      '1297108803': 'COPM',
                      '1111774798': 'NVDB'}

                       # Checked by D3D9 SAGE engine games
KNOWN_FOURCC_FORMATS = ('EXT1', 'FXT1', 'GXT1', 'HXT1',
                       # Checked by various D3D8 and D3D9 games
                        'AL16', 'AR16', ' R16', ' L16',
                       # FOURCCs specific to Freelancer
                        'DAA1', 'DAA8', 'DAOP', 'DAOT')

# list of known DDraw FOURCCs
DDRAW_FOURCC_FORMATS = {'827611204' : 'DXT1',
                        '844388420' : 'DXT2',
                        '861165636' : 'DXT3',
                        '877942852' : 'DXT4',
                        '894720068' : 'DXT5',
                        '808801865' : 'IV50', # Used by Conquest: Frontier Wars
                        '842094169' : 'YV12', # Used by Ultima IX: Ascension and Will Rock
                        '844715353' : 'YUY2',
                        '1129469520': 'PVRC',} # Used by Deathtrap Dungeon (no idea what it is)

# D3D vertex buffer capability flags
D3DVBCAPS_SYSTEMMEMORY = 0x00000800
D3DVBCAPS_WRITEONLY    = 0x00010000
D3DVBCAPS_OPTIMIZED    = 0x80000000
D3DVBCAPS_DONOTCLIP    = 0x00000001

# D3D draw flags
D3DDP_WAIT               = 0x00000001
D3DDP_OUTOFORDER         = 0x00000002
D3DDP_DONOTCLIP          = 0x00000004
D3DDP_DONOTUPDATEEXTENTS = 0x00000008
D3DDP_DONOTLIGHT         = 0x00000010

# D3D process vertices flags
D3DVOP_TRANSFORM = 0x00000001
D3DVOP_CLIP      = 0x00000004
D3DVOP_EXTENTS   = 0x00000008
D3DVOP_LIGHT     = 0x00000400

######################### Glide1x, Glide2x, Glide3x ############################
# texture formats
GLIDE_TEXTURE_DOWNLOAD_CALL = 'grTexDownloadMipMap'
GLIDE_TEXTURE_ALLOCATE_CALL = 'guTexAllocateMemory'
GLIDE_TEXTURE_FORMAT_IDENTIFIER = 'format = '
GLIDE_TEXTURE_FORMAT_IDENTIFIER_LENGTH = len(GLIDE_TEXTURE_FORMAT_IDENTIFIER)
GLIDE_TEXTURE_FORMAT_IDENTIFIER2 = 'fmt = '
GLIDE_TEXTURE_FORMAT_IDENTIFIER2_LENGTH = len(GLIDE_TEXTURE_FORMAT_IDENTIFIER2)
# TMUs
GLIDE_TMU_IDENTIFIER = 'tmu = '
GLIDE_TMU_IDENTIFIER_LENGTH = len(GLIDE_TMU_IDENTIFIER)
# depth buffer modes
GLIDE_DEPTH_BUFFER_MODE_CALL = 'grDepthBufferMode'
GLIDE_DEPTH_BUFFER_MODE_IDENTIFIER = 'mode = '
GLIDE_DEPTH_BUFFER_MODE_IDENTIFIER_LENGTH = len(GLIDE_DEPTH_BUFFER_MODE_IDENTIFIER)
GLIDE_DEPTH_BUFFER_MODE_IDENTIFIER_END = ')'
# LFB write modes
GLIDE_LFB_CALL = 'grLfbWriteMode'
GLIDE_LFB_CALL2 = 'grLfbLock'
GLIDE_LFB_CALL3 = 'grLfbWriteRegion'
GLIDE_LFB_CALL4 = 'grLfbReadRegion'
GLIDE_LFB_WRITE_MODE_IDENTIFIER = 'mode = '
GLIDE_LFB_WRITE_MODE_IDENTIFIER_LENGTH = len(GLIDE_LFB_WRITE_MODE_IDENTIFIER)
GLIDE_LFB_WRITE_MODE_IDENTIFIER2 = 'writeMode = '
GLIDE_LFB_WRITE_MODE_IDENTIFIER2_LENGTH = len(GLIDE_LFB_WRITE_MODE_IDENTIFIER2)
GLIDE_LFB_WRITE_MODE_IDENTIFIER3 = 'src_format = '
GLIDE_LFB_WRITE_MODE_IDENTIFIER3_LENGTH = len(GLIDE_LFB_WRITE_MODE_IDENTIFIER3)
# buffer types
GLIDE_BUFFER_TYPE_IDENTIFIER = 'buffer = '
GLIDE_BUFFER_TYPE_IDENTIFIER_LENGTH = len(GLIDE_BUFFER_TYPE_IDENTIFIER)
GLIDE_BUFFER_TYPE_IDENTIFIER2 = 'dst_buffer = '
GLIDE_BUFFER_TYPE_IDENTIFIER2_LENGTH = len(GLIDE_BUFFER_TYPE_IDENTIFIER2)
GLIDE_BUFFER_TYPE_IDENTIFIER3 = 'src_buffer = '
GLIDE_BUFFER_TYPE_IDENTIFIER3_LENGTH = len(GLIDE_BUFFER_TYPE_IDENTIFIER3)
# hint types and values
GLIDE_HINTS_CALL = 'grHints'
GLIDE_HINTS_IDENTIFIER = 'hintMask = '
GLIDE_HINTS_IDENTIFIER_LENGTH = len(GLIDE_HINTS_IDENTIFIER)
GLIDE_HINTS_IDENTIFIER_END = ')'
GLIDE_HINTS_SPLIT_DELIMITER = '|'
GLIDE_HINTS_SKIP_IDENTIFIER = 'hintMask = 0x0'
# vertex layouts
GLIDE_VERTEX_LAYOUT_CALL = 'grVertexLayout'
GLIDE_VERTEX_LAYOUT_IDENTIFIER = 'param = '
GLIDE_VERTEX_LAYOUT_IDENTIFIER_LENGTH = len(GLIDE_VERTEX_LAYOUT_IDENTIFIER)
GLIDE_VERTEX_LAYOUT_SKIP_IDENTIFIER = 'mode = GR_PARAM_DISABLE'
# coordinate spaces
GLIDE_COORDINATE_SPACE_CALL = 'grCoordinateSpace'
GLIDE_COORDINATE_SPACE_IDENTIFIER = 'mode = '
GLIDE_COORDINATE_SPACE_IDENTIFIER_LENGTH = len(GLIDE_COORDINATE_SPACE_IDENTIFIER)
GLIDE_COORDINATE_SPACE_IDENTIFIER_END = ')'
######################### Glide1x, Glide2x, Glide3x ############################

####################### DDRAW, D3D3, D3D5, D3D6, D3D7 ##########################
# device type
DEVICE_CREATION_CALL_DDRAW = '::CreateDevice'
DEVICE_CREATION_CALL_D3D3 = 'IDirectDrawSurface::QueryInterface'
DEVICE_TYPE_IDENTIFIER_DDRAW = 'rclsid = '
DEVICE_TYPE_IDENTIFIER_DDRAW_LENGTH = len(DEVICE_TYPE_IDENTIFIER_DDRAW)
DEVICE_TYPE_IDENTIFIER_D3D3 = 'riid = '
DEVICE_TYPE_IDENTIFIER_D3D3_LENGTH = len(DEVICE_TYPE_IDENTIFIER_D3D3)
DEVICE_TYPE_VALUES_D3D3 = ('IID_IDirect3DHALDevice',
                           'IID_IDirect3DRGBDevice',
                           'IID_IDirect3DRampDevice')
DEVICE_TYPE_SKIP_IDENTIFIERS_DDRAW  = ('uuid(aef72d43-b09a-4b7b-b798-c68a772d722a)',  # WineD3D device GUID
                                       'IID_IDirect3DWineDevice') # WineD3D device GUID (decoded)
# render states
RENDER_STATES_CALL_DDRAW = '::SetRenderState'
RENDER_STATES_IDENTIFIER_DDRAW = 'D3DRENDERSTATE_'
RENDER_STATES_IDENTIFIER_DDRAW_LENGTH = len(RENDER_STATES_IDENTIFIER_DDRAW)
# texture stage types
TEXTURE_STAGE_TYPE_IDENTIFIER_DDRAW = 'd3dTexStageStateType ='
TEXTURE_STAGE_TYPE_IDENTIFIER_DDRAW_LENGTH = len(TEXTURE_STAGE_TYPE_IDENTIFIER_DDRAW)
# texture stage states
TEXTURE_STAGE_STATE_IDENTIFIER_DDRAW = 'dwState ='
TEXTURE_STAGE_STATE_IDENTIFIER_DDRAW_LENGTH = len(TEXTURE_STAGE_STATE_IDENTIFIER_DDRAW)
# process vertices flags
PROCESS_VERTICES_FLAGS_CALL = '::ProcessVertices'
PROCESS_VERTICES_FLAGS_IDENTIFIER = 'dwVertexOp ='
PROCESS_VERTICES_FLAGS_IDENTIFIER_LENGTH = len(PROCESS_VERTICES_FLAGS_IDENTIFIER)
PROCESS_VERTICES_FLAGS_IDENTIFIER2 = 'dwFlags ='
PROCESS_VERTICES_FLAGS_IDENTIFIER2_LENGTH = len(PROCESS_VERTICES_FLAGS_IDENTIFIER2)
PROCESS_VERTICES_FLAGS_IDENTIFIER2_END = ')'
PROCESS_VERTICES_FLAGS_SPLIT_DELIMITER = '|'
PROCESS_VERTICES_FLAGS_SKIP_IDENTIFIER = 'dwVertexOp = 0' # can be 0 or 0x0
PROCESS_VERTICES_FLAGS_SKIP_IDENTIFIER2 = 'dwFlags = 0' # can be 0 or 0x0
# execute buffer opcodes
EXECUTE_BUFFER_DUMP_IDENTIFIER = 'ExecuteBufferDump'
EXECUTE_BUFFER_OPCODE_IDENTIFIER = 'D3DOP_'
EXECUTE_BUFFER_OPCODE_IDENTIFIER_LENGTH = len(EXECUTE_BUFFER_OPCODE_IDENTIFIER)
# execute buffer process vertices flags
PROCESS_VERTICES_FLAGS_IDENTIFIER_EB = 'D3DPROCESSVERTICES_'
PROCESS_VERTICES_FLAGS_IDENTIFIER_EB_LENGTH = len(PROCESS_VERTICES_FLAGS_IDENTIFIER2)
PROCESS_VERTICES_FLAGS_EB_SPLIT_DELIMITER = '|'
# cooperative level flags
COOPERATIVE_LEVEL_FLAGS_CALL = '::SetCooperativeLevel'
COOPERATIVE_LEVEL_FLAGS_IDENTIFIER = 'dwFlags = '
COOPERATIVE_LEVEL_FLAGS_IDENTIFIER_LENGTH = len(COOPERATIVE_LEVEL_FLAGS_IDENTIFIER)
COOPERATIVE_LEVEL_FLAGS_IDENTIFIER_END = ')'
COOPERATIVE_LEVEL_FLAGS_SPLIT_DELIMITER = '|'
# surface caps
SURFACE_CAPS_CALL = '::CreateSurface'
SURFACE_CAPS_IDENTIFIER = 'dwCaps = '
SURFACE_CAPS2_IDENTIFIER = 'dwCaps2 = '
SURFACE_CAPS_IDENTIFIER_LENGTH = len(SURFACE_CAPS_IDENTIFIER)
SURFACE_CAPS2_IDENTIFIER_LENGTH = len(SURFACE_CAPS2_IDENTIFIER)
SURFACE_CAPS_SPLIT_DELIMITER = '|'
SURFACE_CAPS_SKIP_IDENTIFIER = 'dwCaps = 0x0'
SURFACE_CAPS2_SKIP_IDENTIFIER = 'dwCaps2 = 0x0'
# pixel formats
PIXEL_FORMAT_IDENTIFIER = 'ddpfPixelFormat = '
PIXEL_FORMAT_SKIP_IDENTIFIER = 'ddpfPixelFormat = {dwSize = 0'
PIXEL_FORMAT_FLAGS_IDENTIFIER = 'dwFlags = '
PIXEL_FORMAT_FLAGS_IDENTIFIER_LENGTH = len(PIXEL_FORMAT_FLAGS_IDENTIFIER)
PIXEL_FORMAT_FLAGS_DELIMITER = '|'
PIXEL_FORMAT_FLAGS_SKIP_VALUE = '0x0'
PIXEL_FORMAT_KNOWN_BOGUS_VALUES = ('0x79c00000', '0x79510000', '0x7b000000', '0x3510000')
PIXEL_FORMAT_FOURCC_FLAG = 'DDPF_FOURCC'
PIXEL_FORMAT_IDENTIFIER_FOURCC = 'dwFourCC = '
PIXEL_FORMAT_IDENTIFIER_FOURCC_LENGTH = len(PIXEL_FORMAT_IDENTIFIER_FOURCC)
PIXEL_FORMAT_FOURCC_SKIP_VALUE = '0'
PIXEL_FORMAT_FOURCC_SKIP_VALUE_HEX = '0x0'
PIXEL_FORMAT_KNOWN_BOGUS_FOURCC_VALUES = ('0x79461264', )
PIXEL_FORMAT_PREFIX = 'D3DFMT_'
# vertex buffer caps
VERTEX_BUFFER_CAPS_CALL = '::CreateVertexBuffer'
VERTEX_BUFFER_CAPS_IDENTIFIER = 'dwCaps = '
VERTEX_BUFFER_CAPS_IDENTIFIER_LENGTH = len(SURFACE_CAPS_IDENTIFIER)
VERTEX_BUFFER_CAPS_SPLIT_DELIMITER = '|'
VERTEX_BUFFER_CAPS_SKIP_IDENTIFIER = 'dwCaps = 0x0'
# flip flags
FLIP_FLAGS_CALL = '::Flip'
FLIP_TO_GDI_CALL = '::FlipToGDISurface'
FLIP_FLAGS_IDENTIFIER = 'dwFlags = '
FLIP_FLAGS_IDENTIFIER_LENGTH = len(FLIP_FLAGS_IDENTIFIER)
FLIP_FLAGS_IDENTIFIER_END = ')'
FLIP_FLAGS_SPLIT_DELIMITER = '|'
FLIP_FLAGS_SKIP_IDENTIFIER = 'dwFlags = 0x0'
# draw flags
DRAW_FLAGS_CALL = '::Draw'
DRAW_FLAGS_IDENTIFIER = 'dwFlags ='
DRAW_FLAGS_IDENTIFIER_LENGTH = len(DRAW_FLAGS_IDENTIFIER)
DRAW_FLAGS_IDENTIFIER_END = ')'
DRAW_FLAGS_SPLIT_DELIMITER = '|'
DRAW_FLAGS_SKIP_IDENTIFIER = 'dwFlags = 0' # can be 0 or 0x0
# lock flags
LOCK_FLAGS_CALL_DDRAW = '::Lock'
LOCK_FLAGS_IDENTIFIER_DDRAW = 'dwFlags = '
LOCK_FLAGS_IDENTIFIER_DDRAW_LENGTH = len(LOCK_FLAGS_IDENTIFIER_DDRAW)
LOCK_FLAGS_VALUE_IDENTIFIER_DDRAW = 'DDLOCK_'
LOCK_FLAGS_SKIP_IDENTIFIER_DDRAW = 'dwFlags = 0x0'
LOCK_FLAGS_SPLIT_DELIMITER_DDRAW = '|'
# texture map blend modes
TEXTURE_MAP_BLEND_MODE_VALUE = 'D3DRENDERSTATE_TEXTUREMAPBLEND'
TEXTURE_MAP_BLEND_MODE_IDENTIFIER = 'dwRenderState = '
TEXTURE_MAP_BLEND_MODE_IDENTIFIER_LENGTH = len(TEXTURE_MAP_BLEND_MODE_IDENTIFIER)
TEXTURE_MAP_BLEND_MODE_END = ')'
####################### DDRAW, D3D3, D3D5, D3D6, D3D7 ##########################

############################## D3D8, D3D9Ex, D3D9 ##############################
# check device format vendor hacks
CHECK_DEVICE_FORMAT_CALL = '::CheckDeviceFormat'
CHECK_DEVICE_FORMAT_IDENTIFIER = 'CheckFormat = '
CHECK_DEVICE_FORMAT_IDENTIFIER_LENGTH = len(CHECK_DEVICE_FORMAT_IDENTIFIER)
CHECK_DEVICE_FORMAT_IDENTIFIER_END = ')'
# device type
DEVICE_CREATION_CALL = '::CreateDevice'
DEVICE_TYPE_IDENTIFIER = 'DeviceType = '
DEVICE_TYPE_IDENTIFIER_LENGTH = len(DEVICE_TYPE_IDENTIFIER)
# behavior flags
BEHAVIOR_FLAGS_IDENTIFIER = 'BehaviorFlags = '
BEHAVIOR_FLAGS_IDENTIFIER_LENGTH = len(BEHAVIOR_FLAGS_IDENTIFIER)
BEHAVIOR_FLAGS_SPLIT_DELIMITER = '|'
# present parameters
PRESENT_PARAMETERS_IDENTIFIER = 'pPresentationParameters = &{'
PRESENT_PARAMETERS_SKIP_IDENTIFIER = 'pPresentationParameters = ?'
PRESENT_PARAMETERS_IDENTIFIER_LENGTH = len(PRESENT_PARAMETERS_IDENTIFIER)
PRESENT_PARAMETERS_IDENTIFIER_END = '}'
PRESENT_PARAMETERS_SPLIT_DELIMITER = ','
# present parameter flags are handled separately
PRESENT_PARAMETERS_SKIPPED = ('Flags', 'BackBufferWidth', 'BackBufferHeight', 'hDeviceWindow', 'Windowed', 'FullScreen_RefreshRateInHz')
PRESENT_PARAMETERS_VALUE_SPLIT_DELIMITER = ' = '
# present parameter flags
PRESENT_PARAMETER_FLAGS_IDENTIFIER = ', Flags = '
PRESENT_PARAMETER_FLAGS_IDENTIFIER_LENGTH = len(PRESENT_PARAMETER_FLAGS_IDENTIFIER)
PRESENT_PARAMETER_FLAGS_SKIP_IDENTIFIER = ', Flags = 0x0'
PRESENT_PARAMETER_FLAGS_SPLIT_DELIMITER = '|'
# process vertices flags
PROCESS_VERTICES_FLAGS_IDENTIFIER3 = 'Flags ='
PROCESS_VERTICES_FLAGS_IDENTIFIER3_LENGTH = len(PROCESS_VERTICES_FLAGS_IDENTIFIER3)
PROCESS_VERTICES_FLAGS_IDENTIFIER3_END = ')'
PROCESS_VERTICES_FLAGS_SKIP_IDENTIFIER3 = 'Flags = 0' # can be 0 or 0x0
# render states
RENDER_STATES_CALL = '::SetRenderState'
RENDER_STATES_IDENTIFIER = 'State = '
RENDER_STATES_IDENTIFIER_LENGTH = len(RENDER_STATES_IDENTIFIER)
RENDER_STATES_PREFIX = 'D3DRS_'
# texture stage types
TEXTURE_STAGE_TYPE_CALL = '::SetTextureStageState'
TEXTURE_STAGE_TYPE_IDENTIFIER = 'Type ='
TEXTURE_STAGE_TYPE_IDENTIFIER_LENGTH = len(TEXTURE_STAGE_TYPE_IDENTIFIER)
# texture stage states
TEXTURE_STAGE_STATE_IDENTIFIER = 'Value ='
TEXTURE_STAGE_STATE_IDENTIFIER_LENGTH = len(TEXTURE_STAGE_STATE_IDENTIFIER)
TEXTURE_STAGE_STATE_VALUE_IDENTIFIER = 'D3D'
TEXTURE_STATE_STATE_SPLIT_DELIMITER = '|'
TEXTURE_STAGE_STATE_IDENTIFIER_END = ')'
# query types
QUERY_TYPE_CALL_D3D8 = '::GetInfo'
QUERY_TYPE_IDENTIFIER_D3D8 = 'DevInfoID = '
QUERY_TYPE_IDENTIFIER_LENGTH_D3D8 = len(QUERY_TYPE_IDENTIFIER_D3D8)
QUERY_TYPE_CALL_D3D9_10_11 = '::CreateQuery'
QUERY_TYPE_IDENTIFIER_D3D9 = 'Type = '
QUERY_TYPE_IDENTIFIER_LENGTH_D3D9 = len(QUERY_TYPE_IDENTIFIER_D3D9)
QUERY_TYPE_IDENTIFIER_D3D10_11 = 'Query = '
QUERY_TYPE_IDENTIFIER_D3D10_11_LENGTH = len(QUERY_TYPE_IDENTIFIER_D3D10_11)
# lock flags
LOCK_FLAGS_CALL = '::Lock'
LOCK_FLAGS_IDENTIFIER = 'Flags = '
LOCK_FLAGS_IDENTIFIER_LENGTH = len(LOCK_FLAGS_IDENTIFIER)
LOCK_FLAGS_IDENTIFIER_END = ')'
LOCK_FLAGS_VALUE_IDENTIFIER = 'D3DLOCK_'
LOCK_FLAGS_SKIP_IDENTIFIER = 'Flags = 0x0'
LOCK_FLAGS_SPLIT_DELIMITER = '|'
# shaders
VERTEX_SHADER_CALL = '::CreateVertexShader'
PIXEL_SHADER_CALL = '::CreatePixelShader'
# D3D10/11 only shader types
COMPUTE_SHADER_CALL = '::CreateComputeShader'
DOMAIN_SHADER_CALL = '::CreateDomainShader'
GEOMETRY_SHADER_CALL = '::CreateGeometryShader'
GEOMETRY_SHADER_WSO_CALL = '::CreateGeometryShaderWithStreamOutput'
HULL_SHADER_CALL = '::CreateHullShader'
VERTEX_SHADER_IDENTIFIER = 'vs_'
VERTEX_SHADER_IDENTIFIER_LENGTH = len(VERTEX_SHADER_IDENTIFIER)
PIXEL_SHADER_IDENTIFIER = 'ps_'
PIXEL_SHADER_IDENTIFIER_LENGTH = len(PIXEL_SHADER_IDENTIFIER)
# D3D10/11 only shader types
COMPUTE_SHADER_IDENTIFIER = 'cs_'
COMPUTE_SHADER_IDENTIFIER_LENGTH = len(COMPUTE_SHADER_IDENTIFIER)
DOMAIN_SHADER_IDENTIFIER = 'ds_'
DOMAIN_SHADER_IDENTIFIER_LENGTH = len(DOMAIN_SHADER_IDENTIFIER)
GEOMETRY_SHADER_IDENTIFIER = 'gs_'
GEOMETRY_SHADER_IDENTIFIER_LENGTH = len(GEOMETRY_SHADER_IDENTIFIER)
HULL_SHADER_IDENTIFIER = 'hs_'
HULL_SHADER_IDENTIFIER_LENGTH = len(HULL_SHADER_IDENTIFIER)
SHADER_VERSION_OFFSET = 3 # x_y (x = major version, y = minor version)
SHADER_NO_DISASSEMBLY_D3D8_9 = 'pFunction = blob'
SHADER_NO_DISASSEMBLY_D3D10_11 = 'pShaderBytecode = blob'
# usage
USAGE_IDENTIFIER = 'Usage = '
USAGE_IDENTIFIER_LENGTH = len(USAGE_IDENTIFIER)
USAGE_IDENTIFIER_END_D3D8 = ')'
USAGE_VALUE_IDENTIFIER = 'D3DUSAGE_'
USAGE_SKIP_IDENTIFIER = 'Flags = 0x0'
USAGE_SKIP_IDENTIFIER_D3D10_11 = 'DXGI_USAGE_'
USAGE_SPLIT_DELIMITER = '|'
# formats
API_ENTRY_FORMAT_BASE_CALL = '::Create'
FORMAT_IDENTIFIER = 'Format = '
FORMAT_IDENTIFIER_LENGTH = len(FORMAT_IDENTIFIER)
# pools
POOL_IDENTIFIER = 'Pool = '
POOL_IDENTIFIER_LENGTH = len(POOL_IDENTIFIER)
# light types
LIGHT_TYPE_CALL = '::SetLight'
LIGHT_TYPE_CALL_SKIP = '::SetLightState' # Exists in D3D6 and earlier
LIGHT_TYPE_IDENTIFIER = 'Type = '
LIGHT_TYPE_IDENTIFIER_LENGTH = len(LIGHT_TYPE_IDENTIFIER)
LIGHT_TYPE_IDENTIFIER2 = 'dltType = '
LIGHT_TYPE_IDENTIFIER2_LENGTH = len(LIGHT_TYPE_IDENTIFIER2)
# vendor hacks
VENDOR_HACK_POINTSIZE = 'State = D3DRS_POINTSIZE,'
VENDOR_HACK_ADAPTIVETESS_X = 'State = D3DRS_ADAPTIVETESS_X,'
VENDOR_HACK_ADAPTIVETESS_Y = 'State = D3DRS_ADAPTIVETESS_Y,'
VENDOR_HACK_IDENTIFIER = 'Value = '
VENDOR_HACK_IDENTIFIER_LENGTH = len(VENDOR_HACK_IDENTIFIER)
VENDOR_HACK_IDENTIFIER_END = ')'
############################## D3D8, D3D9Ex, D3D9 ##############################

################################# D3D10, D3D11 #################################
# device flags (treat these as d3d9 behavior flags for simplicity)
DEVICE_FLAGS_AND_FEATURE_LEVELS_CALL = 'CreateDevice'
DEVICE_FLAGS_IDENTIFIER = 'Flags = '
DEVICE_FLAGS_IDENTIFIER_LENGTH = len(DEVICE_FLAGS_IDENTIFIER)
DEVICE_FLAGS_SKIP_IDENTIFIER = 'Flags = 0x0'
DEVICE_FLAGS_SPLIT_DELIMITER = '|'
# swapchain parameters
SWAPCHAIN_PARAMETERS_CALL = '::CreateSwapChain'
SWAPCHAIN_DEVICE_PARAMETERS_CALL = 'CreateDeviceAndSwapChain'
SWAPCHAIN_PARAMETERS_IDENTIFIER = 'pDesc = &{'
SWAPCHAIN_PARAMETERS_IDENTIFIER_2 = 'pSwapChainDesc = &{'
SWAPCHAIN_PARAMETERS_SKIP_IDENTIFIER = 'pDesc = NULL'
SWAPCHAIN_PARAMETERS_SKIP_IDENTIFIER_2 = 'pSwapChainDesc = NULL'
SWAPCHAIN_PARAMETERS_IDENTIFIER_LENGTH = len(SWAPCHAIN_PARAMETERS_IDENTIFIER)
SWAPCHAIN_PARAMETERS_IDENTIFIER_LENGTH_2 = len(SWAPCHAIN_PARAMETERS_IDENTIFIER_2)
SWAPCHAIN_PARAMETERS_IDENTIFIER_END = '}, pFullscreenDesc ='
SWAPCHAIN_PARAMETERS_IDENTIFIER_END_2 = '}, ppSwapChain ='
SWAPCHAIN_PARAMETERS_SPLIT_DELIMITER = ','
SWAPCHAIN_PARAMETERS_CAPTURED = ('AlphaMode', 'BufferCount', 'BufferUsage', 'Flags', 'Format',
                                 'ScanlineOrdering', 'Quality', 'Count', 'Scaling', 'Stereo', 'SwapEffect')
SWAPCHAIN_PARAMETERS_VALUE_SPLIT_DELIMITER = ' = '
SWAPCHAIN_BUFFER_USAGE_VALUE_SPLIT_DELIMITER = '|'
SWAPCHAIN_FLAGS_VALUE_SPLIT_DELIMITER = '|'
# feature levels
FEATURE_LEVELS_IDENTIFIER = 'pFeatureLevels = {'
FEATURE_LEVELS_IDENTIFIER_LENGTH = len(FEATURE_LEVELS_IDENTIFIER)
FEATURE_LEVELS_IDENTIFIER_ONE = 'pFeatureLevels = &'
FEATURE_LEVELS_IDENTIFIER_ONE_LENGTH = len(FEATURE_LEVELS_IDENTIFIER_ONE)
FEATURE_LEVELS_SKIP_IDENTIFIER = 'pFeatureLevels = NULL'
FEATURE_LEVELS_IDENTIFIER_END = '}'
# rastizer state
RASTIZER_STATE_CALL = '::CreateRasterizerState'
RASTIZER_STATE_IDENTIFIER = 'pRasterizerDesc = &{'
RASTIZER_STATE_IDENTIFIER_LENGTH = len(RASTIZER_STATE_IDENTIFIER)
RASTIZER_STATE_IDENTIFIER_END = '}'
RASTIZER_STATE_SKIPPED = ('DepthBias', 'DepthBiasClamp', 'SlopeScaledDepthBias')
RASTIZER_STATE_VALUE_SPLIT_DELIMITER = ' = '
# blend state
BLEND_STATE_CALL = '::CreateBlendState'
BLEND_STATE_IDENTIFIER = 'pBlendStateDesc = &{'
BLEND_STATE_IDENTIFIER_LENGTH = len(RASTIZER_STATE_IDENTIFIER)
BLEND_STATE_IDENTIFIER_END_D3D10 = ', BlendEnable = '
BLEND_STATE_IDENTIFIER_END_D3D11 = ', RenderTarget = '
# bind flags
BIND_FLAGS_IDENTIFIER = 'BindFlags = '
BIND_FLAGS_IDENTIFIER_LENGTH = len(BIND_FLAGS_IDENTIFIER)
BIND_FLAGS_SKIP_IDENTIFIER = 'BindFlags = 0x0'
BIND_FLAGS_SPLIT_DELIMITER = '|'
################################# D3D10, D3D11 #################################

def sigterm_handler(signum, frame):
    try:
        logger.critical('Halting processing due due to SIGTERM...')
    except:
        pass

    raise SystemExit(0)

def sigint_handler(signum, frame):
    try:
        logger.critical('Halting processing due to SIGINT...')
    except:
        pass

    raise SystemExit(0)

class TraceStats:
    '''Trace parser for statistics generation'''

    # these values aren't usually included in any headers
    @classmethod
    def d3d8_query_type(cls, value):
        try:
            match int(value):
                case 1: return 'D3DDEVINFOID_TEXTUREMANAGER'
                case 2: return 'D3DDEVINFOID_D3DTEXTUREMANAGER'
                case 3: return 'D3DDEVINFOID_TEXTURING'
                case 4: return 'D3DDEVINFOID_VCACHE'
                case 5: return 'D3DDEVINFOID_RESOURCEMANAGER'
                case 6: return 'D3DDEVINFOID_VERTEXSTATS'
                case _: return None

        except ValueError:
            return None

    @classmethod
    def ddraw_texture_map_mode(cls, value):
        try:
            # apitrace may not do the conversion, so we'll have to do it ourselves
            match int(value):
                case 1: return 'D3DTBLEND_DECAL'
                case 2: return 'D3DTBLEND_MODULATE'
                case 3: return 'D3DTBLEND_DECALALPHA'
                case 4: return 'D3DTBLEND_MODULATEALPHA'
                case 5: return 'D3DTBLEND_DECALMASK'
                case 6: return 'D3DTBLEND_MODULATEMASK'
                case 7: return 'D3DTBLEND_COPY'
                case 8: return 'D3DTBLEND_ADD'
                case _: return  None

        except ValueError:
            return None

    @classmethod
    def detect_potential_vendor_hack(cls, vendor_hack_value_int, trace_line):
        potential_vendor_hack_value = None

        # check for values between 0x7fa00000 and 0x7fa10000, as that seems to have been a
        # range used by ATI/AMD to enable/disable and configure all sort of behavior
        if (VENDOR_HACK_POINTSIZE in trace_line and
            vendor_hack_value_int > 2141192192 and vendor_hack_value_int < 2141257728):
            potential_vendor_hack_value = hex(vendor_hack_value_int)
        # warn for any unexpected values which properly translate to FOURCCs
        else:
            try:
                vendor_hack_fourcc = vendor_hack_value_int.to_bytes(4, 'little').decode('ascii')
                # some values may decode properly but will not be actual FOURCCs
                # also account for whitespace in some FOURCCs, such as for R16
                if vendor_hack_fourcc.strip().isalnum():
                    potential_vendor_hack_value = vendor_hack_fourcc
            except UnicodeDecodeError:
                pass

        return potential_vendor_hack_value

    def __init__(self, trace_input_paths, json_export_path, application_name, application_link,
                 apis_to_skip, shader_dump, apitrace_path, use_wine_for_apitrace, force_api_level):
        if trace_input_paths is not None:
            self.trace_input_paths = trace_input_paths[0]
        else:
            self.trace_input_paths = None

        if json_export_path is None:
            if self.trace_input_paths is None or len(self.trace_input_paths) > 1:
                self.json_export_path = os.path.join(JSON_EXPORT_FOLDER_NAME,
                                                     JSON_EXPORT_DEFAULT_FILE_NAME)
            else:
                trace_file_name = os.path.basename(self.trace_input_paths[0]).rsplit('.', 1)[0]
                # compressed trace name handling
                if trace_file_name.endswith('.trace'):
                    trace_file_name = trace_file_name.rsplit('.', 1)[0]
                self.json_export_path = os.path.join(JSON_EXPORT_FOLDER_NAME, ''.join((trace_file_name, '.json')))
        else:
            self.json_export_path = json_export_path

        if apitrace_path is None:
            self.apitrace_path = shutil.which('apitrace')
            if self.apitrace_path is None:
                logger.critical('Unable to find apitrace. Please ensure it is in $PATH or use -a to specify the full path.')
                raise SystemExit(1)

        else:
            if os.path.isfile(apitrace_path):
                self.apitrace_path = apitrace_path
            else:
                logger.critical('Invalid apitrace path specified.')
                raise SystemExit(2)

        self.use_wine_for_apitrace = use_wine_for_apitrace

        try:
            if self.use_wine_for_apitrace:
                subprocess_params = ('wine', self.apitrace_path, 'version')
            else:
                subprocess_params = (self.apitrace_path, 'version')

            apitrace_check_subprocess = subprocess.run(subprocess_params,
                                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                                       check=True)
            apitrace_check_output = apitrace_check_subprocess.stdout.decode('utf-8').split()

            try:
                logger.debug(f'Using apitrace version {apitrace_check_output[1]}')
                if apitrace_check_output[0] != 'apitrace' and float(apitrace_check_output[1]) < 12.0:
                    logger.critical('Invalid apitrace version. Please use at least apitrace 12.0.')
                    raise SystemExit(3)
            except ValueError:
                logger.critical('Invalid apitrace executable')
                raise SystemExit(4)

        except:
            logger.critical('Invalid apitrace executable')
            raise SystemExit(5)

        if apis_to_skip is not None:
            self.apis_to_skip = [api.strip().upper() if api.strip().upper() != 'D3D9EX' else 'D3D9Ex' for api in apis_to_skip.split(',')]
            logger.info(f'Skiping APIs: {self.apis_to_skip}')
        else:
            self.apis_to_skip = None

        self.force_api_level = force_api_level
        self.shader_dump = shader_dump

        self.compressed_trace = False
        self.binary_name_raw = None
        self.binary_name = None
        self.application_name = application_name
        self.application_link = application_link
        self.traceappnames_api = None
        self.api = None
        self.stats_dictionaries = {}
        for stat_type in STATS_TYPE_DECODE.keys():
            self.stats_dictionaries[stat_type] = {}
        self.shader_dump_call_array = []

        self.process_queue = queue.Queue(maxsize=TRACE_PARSE_QUEUE_SIZE)
        self.api_skip = threading.Event()
        self.dump_skip = threading.Event()
        self.parse_loop = threading.Event()
        self.process_loop = threading.Event()
        self.json_output = {JSON_BASE_KEY: []}

    def process_traces(self):
        for trace_path in self.trace_input_paths:
            if os.path.isfile(trace_path):
                self.traceappnames_api = None
                self.api_skip.clear()

                logger.info(f'Processing trace: {trace_path}')

                self.binary_name_raw, file_extension = os.path.basename(trace_path).rsplit('.', 1)
                if file_extension == 'zst':
                    trace_path_final = os.path.join(os.path.dirname(trace_path), self.binary_name_raw)
                    self.binary_name_raw = self.binary_name = self.binary_name_raw.rsplit('.', 1)[0]
                    self.compressed_trace = True
                else:
                    trace_path_final = trace_path
                    self.binary_name = self.binary_name_raw
                # workaround for renamed generic game/Game.exe apitraces
                if (self.binary_name_raw.upper().startswith('GAME') and
                    self.binary_name_raw not in TRACE_NAME_EXCEPTION_LIST):
                    self.binary_name = self.binary_name_raw[:4]
                # workaround for games with multiple editions or that support multiple APIs
                elif (self.binary_name_raw.endswith('_') and
                      self.binary_name_raw not in TRACE_NAME_EXCEPTION_LIST):
                    while self.binary_name.endswith('_'):
                        self.binary_name = self.binary_name[:-1]

                if self.application_name is not None:
                    logger.info(f'Using application name: {self.application_name}')
                elif TRACEAPPNAMES_IS_IMPORTED:
                    try:
                        self.application_name = TraceAppNames.get(self.binary_name_raw)[0]
                        if self.application_name is not None:
                            logger.info(f'Application name found in traceappnames repository: {self.application_name}')
                    except TypeError:
                        pass
                # use the binary name as an application name if it is undertermined at this point
                if self.application_name is None:
                    logger.info(f'Defaulting application name to: {self.binary_name}')
                    self.application_name = self.binary_name

                if self.application_link is not None:
                    logger.info(f'Using application link: {self.application_link}')
                elif TRACEAPPNAMES_IS_IMPORTED:
                    try:
                        self.application_link = TraceAppNames.get(self.binary_name_raw)[1]
                        if self.application_link is not None:
                            logger.info(f'Application link found in traceappnames repository: {self.application_link}')
                    except TypeError:
                        pass

                if TRACEAPPNAMES_IS_IMPORTED:
                    try:
                        self.traceappnames_api = TraceAppNames.get(self.binary_name_raw)[2]
                        if self.traceappnames_api is not None:
                            logger.info(f'Application API found in traceappnames repository: {self.traceappnames_api}')
                    except TypeError:
                        pass

                    if self.apis_to_skip is not None and self.traceappnames_api in self.apis_to_skip:
                        logger.info('Skipped trace due to API filter')
                        continue

                if self.compressed_trace:
                    try:
                        logger.info('Decompressing trace file...')
                        subprocess.run(['zstd', '-d', '-f', trace_path, '-o', trace_path_final],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       check=True)
                    except subprocess.CalledProcessError:
                        logger.critical(f'Unable to decompress trace file: {trace_path}')
                        raise SystemExit(6)

                # mind the -v (verbose) flag here, otherwise apitrace dump will skip various calls :/
                if self.use_wine_for_apitrace:
                    subprocess_params = ('wine', self.apitrace_path, 'dump', '-v',
                                         '--multiline=false','--color=never', trace_path_final)
                else:
                    subprocess_params = (self.apitrace_path, 'dump', '-v',
                                         '--multiline=false', '--color=never', trace_path_final)

                process_thread = threading.Thread(target=self.trace_parse_worker, args=())

                try:
                    if self.traceappnames_api is not None and self.force_api_level:
                        self.api = TRACE_API_OVERRIDES.get(self.binary_name_raw, None)
                        if self.api is not None:
                            logger.info(f'Forcing traceappnames API level: {self.api}')

                    # API detection prepass
                    if self.api is None:
                        logger.debug('Starting API detection prepass...')

                        api_prepass_subprocess = subprocess.Popen(subprocess_params, bufsize=0,
                                                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                                                  text=True)

                        while self.api == None:
                            trace_chunk_line = api_prepass_subprocess.stdout.readline()

                            if trace_chunk_line == '' and api_prepass_subprocess.poll() is not None:
                                logger.critical('Unable to detected any supported API level')
                                raise SystemExit(7)
                            else:
                                self.trace_api_prepass(trace_chunk_line)

                        api_prepass_subprocess.terminate()

                    # API based parsing skip logic
                    if self.traceappnames_api is None and self.apis_to_skip is not None and self.api in self.apis_to_skip:
                        self.api_skip.set()

                    # Skip shader dumps on fixed function only APIs
                    elif self.shader_dump and self.api in SHADER_DUMP_SKIP_API_LEVELS:
                        self.dump_skip.set()

                    # actual trace parsing, with a determined API
                    else:
                        self.process_loop.set()

                        # start trace processing thread
                        process_thread.daemon = True
                        process_thread.start()

                        self.parse_loop.set()

                        trace_chunk_line_count = 0
                        trace_chunk_lines = []

                        trace_dump_subprocess = subprocess.Popen(subprocess_params, bufsize=0,
                                                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                                                 text=True)

                        while self.parse_loop.is_set():
                            trace_chunk_line = trace_dump_subprocess.stdout.readline()

                            if trace_chunk_line == '' and trace_dump_subprocess.poll() is not None:
                                # flush any pending chunk lines
                                if len(trace_chunk_lines):
                                    self.process_queue.put(trace_chunk_lines)
                                self.parse_loop.clear()
                                logger.info('End of trace dump output detected')
                            else:
                                trace_chunk_line_count += 1
                                trace_chunk_lines.append(trace_chunk_line)

                                if trace_chunk_line_count == TRACE_PARSE_CHUNK_CALLS:
                                    self.process_queue.put(trace_chunk_lines)
                                    trace_chunk_line_count = 0
                                    trace_chunk_lines = []

                except:
                    logger.critical('Critical exception during the apitrace dump process')
                    # uncomment for debugging purposes only
                    #logger.error(traceback.format_exc())
                    self.parse_loop.clear()

                # signal the termination of the processing thread
                self.process_loop.clear()
                # ensure the process_queue is drained
                self.process_queue.join()
                try:
                    # ensure the processsing thread has halted
                    process_thread.join()
                except RuntimeError:
                    pass

                if not self.api_skip.is_set() and not self.dump_skip.is_set():
                    if not self.shader_dump:
                        return_dictionary = {}
                        return_dictionary['binary_name'] = self.binary_name
                        return_dictionary['name'] = self.application_name
                        if self.application_link is not None:
                            return_dictionary['link'] = self.application_link

                        for stats_type in self.stats_dictionaries.keys():
                            if len(self.stats_dictionaries[stats_type]) > 0:
                                return_dictionary[STATS_TYPE_DECODE[stats_type]] = self.stats_dictionaries[stats_type]

                        self.json_output[JSON_BASE_KEY].append(return_dictionary)

                    elif len(self.shader_dump_call_array) > 0:
                        logger.info(f'Dumping {len(self.shader_dump_call_array)} shader binaries...')

                        # split the shader dump call numbers into strings of a size equal to SHADER_DUMPS_CALL_CHUNK_SIZE
                        # in order to circumvent the "OSError: [Errno 7] Argument list too long" exception on shader heavy apitraces
                        shader_dump_call_strings = [','.join(self.shader_dump_call_array[chunk:chunk + SHADER_DUMPS_CALL_CHUNK_SIZE])
                                                    for chunk in range(0, len(self.shader_dump_call_array), SHADER_DUMPS_CALL_CHUNK_SIZE)]
                        current_path = os.getcwd()
                        trace_path_final_absolute = os.path.join(current_path, trace_path_final)
                        dump_path_final_absolute = os.path.join(current_path, SHADER_DUMPS_FOLDER_NAME)

                        for shader_dump_call_string in shader_dump_call_strings:
                            logger.debug(f'Dumping shader binaries on calls: {shader_dump_call_string}')

                            if self.use_wine_for_apitrace:
                                subprocess_params = ('wine', self.apitrace_path, 'dump', '--blob', f'--calls={shader_dump_call_string}', trace_path_final_absolute)
                            else:
                                subprocess_params = (self.apitrace_path, 'dump', '--blob', f'--calls={shader_dump_call_string}', trace_path_final_absolute)

                            subprocess.run(subprocess_params, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                            cwd=dump_path_final_absolute, check=True)

                    logger.info('Trace processing complete')
                elif self.api_skip.is_set():
                    logger.info('Skipped trace due to API filter')
                else:
                    logger.info('No shaders to dump for API level')

                if self.compressed_trace:
                    try:
                        logger.info('Removing decompressed trace file...')
                        os.remove(trace_path_final)
                    except:
                        logger.error(f'Unable to clean up trace: {trace_path_final}')

                # reset state between processed traces
                self.compressed_trace = False
                self.binary_name_raw = None
                self.binary_name = None
                #self.application_name = None
                #self.application_link = None
                self.traceappnames_api = None
                self.api = None
                if not self.shader_dump:
                    for stat_type in STATS_TYPE_DECODE.keys():
                        self.stats_dictionaries[stats_type] = {}
                else:
                    self.shader_dump_call_array = []

            else:
                logger.warning(f'File not found, skipping: {trace_path}')

        # a dictionary length of 2 would mean only the name and binary_name
        # are determined, so no apitrace data was actually parsed and saved
        if (not self.shader_dump and len(self.json_output[JSON_BASE_KEY]) > 0
                                 and len(self.json_output[JSON_BASE_KEY][0]) > 2):
            json_export = json.dumps(self.json_output, sort_keys=True, indent=4,
                                     separators=(',', ': '), ensure_ascii=False)
            logger.debug(f'JSON export output is: {json_export}')

            if os.path.exists(self.json_export_path):
                backup_path = ''.join((self.json_export_path, '.bak'))
                shutil.copy2(self.json_export_path, backup_path)
                logger.info(f'Existing JSON export backed up as: {backup_path}')

            with open(self.json_export_path, 'w') as file:
                file.write(json_export)

            logger.info('JSON export complete')

    def trace_api_prepass(self, trace_line_raw):
        # raw lines end with a newline, so strip that out
        trace_line = trace_line_raw.rstrip()

        #logger.debug(f'Processing line: {trace_line}')

        # early skip embedded full line comments
        if trace_line.startswith('//'):
            return

        # no need to do more than one split, as we only need
        # the trace line number and later on the api call name
        split_line = trace_line.split(maxsplit=1)

        # apitraces which end abruptly can output unnumbered or
        # blank lines, which will raise ValueError or IndexError
        try:
            trace_line_counter = int(split_line[0])
            # drop the counter from the trace line going forward
            trace_line = split_line[1]

            call = trace_line[:trace_line.find(API_ENTRY_CALL_DELIMITER)]

            for key, value in API_ENTRY_CALLS.items():
                if key in call:
                    logger.debug(f"Found API entry call on line {trace_line_counter}")

                    self.api = value

                    if self.traceappnames_api is not None and self.traceappnames_api != self.api:
                        api_override = TRACE_API_OVERRIDES.get(self.binary_name_raw, None)
                        if api_override is None:
                            logger.warning(f'Traceappnames API value is mismatched: {self.api}')
                        elif self.traceappnames_api == api_override:
                            logger.info(f'Known API value override detected: {api_override}')
                            self.api = api_override
                        else:
                            logger.error('Unexpected API override value')
                    else:
                        logger.info(f'Detected API: {self.api}')

                    break
        except:
            return

    def trace_parse_worker(self):
        while self.process_loop.is_set() or not self.process_queue.empty():
            logger.debug(f'Items in the processing queue: {self.process_queue.qsize()}')

            try:
                trace_chunk_lines = self.process_queue.get(block=True, timeout=5)
                trace_line_counter = 0

                for trace_line_raw in trace_chunk_lines:
                    # raw lines end with a newline, so strip that out
                    trace_line = trace_line_raw.rstrip()

                    #logger.info(f'Processing line: {trace_line}')

                    # early skip embedded full line comments
                    if trace_line.startswith('//'):
                        continue

                    # no need to do more than one split, as we only need
                    # the trace line number and later on the api call name
                    split_line = trace_line.split(maxsplit=1)

                    fake_call = trace_line.endswith(APITRACE_FAKE_CALL_IDENTIFIER)
                    execute_buffer_dump_line = False
                    glide_entry_call = False

                    # apitraces which end abruptly can output unnumbered or
                    # blank lines, which will raise ValueError or IndexError
                    try:
                        trace_line_counter = int(split_line[0])
                        # drop the counter from the trace line going forward
                        trace_line = split_line[1]

                        # older versions of apitrace used a lowercase variant, so be case insensitive about it
                        execute_buffer_dump_line = trace_line.upper().startswith(EXECUTE_BUFFER_DUMP_IDENTIFIER.upper())

                        glide_entry_call = trace_line.startswith(API_ENTRY_GLIDE_IDENTIFIER)
                    except:
                        continue

                    # early skip any fake calls we're not particularly interested in parsing
                    if fake_call and not execute_buffer_dump_line and not glide_entry_call:
                        #logger.debug(f'Skipped parsing of fake call on line {trace_line_counter}')
                        continue

                    if (API_ENTRY_CALL_IDENTIFIER in trace_line or execute_buffer_dump_line or
                        self.api in API_FAMILY_GLIDE or # Glide does not split calls with an identifier
                        any(api_base_call in trace_line for api_base_call in API_BASE_CALLS.keys())):
                        # parse API calls
                        if not execute_buffer_dump_line:
                            split_line = trace_line.split(API_ENTRY_CALL_DELIMITER, 1)

                            call = split_line[0]

                            existing_value = self.stats_dictionaries[STATS_API_CALLS].get(call, 0)
                            self.stats_dictionaries[STATS_API_CALLS][call] = existing_value + 1

                            # drop the call string from the trace line going forward
                            trace_line = split_line[1]
                        else:
                            # execute buffer dumps or other fake calls we want to parse
                            call = ''

                        # fast path for shader dumps
                        if self.shader_dump:
                            if self.api == 'D3D8' or self.api == 'D3D9Ex' or self.api == 'D3D9':
                                if VERTEX_SHADER_CALL in call or PIXEL_SHADER_CALL in call:
                                    logger.debug(f'Found shader on line {trace_line_counter}')

                                    if SHADER_DUMP_SKIP_IDENTIFIER_D3D8_9 not in trace_line:
                                        self.shader_dump_call_array.append(str(trace_line_counter))

                            elif self.api == 'D3D10' or self.api == 'D3D11':
                                if (VERTEX_SHADER_CALL in call or PIXEL_SHADER_CALL in call or
                                    COMPUTE_SHADER_CALL in call or DOMAIN_SHADER_CALL in call or
                                    GEOMETRY_SHADER_CALL in call or HULL_SHADER_CALL in call):
                                    logger.debug(f'Found shader on line {trace_line_counter}')

                                    if SHADER_DUMP_SKIP_IDENTIFIER_D3D10_11 not in trace_line:
                                        self.shader_dump_call_array.append(str(trace_line_counter))

                        elif self.api in API_FAMILY_GLIDE:
                            if GLIDE_TEXTURE_DOWNLOAD_CALL in call:
                                logger.debug(f'Found texture formats on line {trace_line_counter}')

                                texture_format_start = trace_line.find(GLIDE_TEXTURE_FORMAT_IDENTIFIER) + GLIDE_TEXTURE_FORMAT_IDENTIFIER_LENGTH
                                texture_format = trace_line[texture_format_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                 texture_format_start)].strip()

                                existing_value = self.stats_dictionaries[STATS_FORMATS].get(texture_format, 0)
                                self.stats_dictionaries[STATS_FORMATS][texture_format] = existing_value + 1

                                tmu_start = trace_line.find(GLIDE_TMU_IDENTIFIER) + GLIDE_TMU_IDENTIFIER_LENGTH
                                tmu = trace_line[tmu_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                           tmu_start)].strip()

                                existing_value = self.stats_dictionaries[STATS_TMUS].get(tmu, 0)
                                self.stats_dictionaries[STATS_TMUS][tmu] = existing_value + 1

                            elif GLIDE_TEXTURE_ALLOCATE_CALL in call:
                                logger.debug(f'Found texture formats on line {trace_line_counter}')

                                texture_format_start = trace_line.find(GLIDE_TEXTURE_FORMAT_IDENTIFIER2) + GLIDE_TEXTURE_FORMAT_IDENTIFIER2_LENGTH
                                texture_format = trace_line[texture_format_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                 texture_format_start)].strip()

                                existing_value = self.stats_dictionaries[STATS_FORMATS].get(texture_format, 0)
                                self.stats_dictionaries[STATS_FORMATS][texture_format] = existing_value + 1

                                tmu_start = trace_line.find(GLIDE_TMU_IDENTIFIER) + GLIDE_TMU_IDENTIFIER_LENGTH
                                tmu = trace_line[tmu_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                           tmu_start)].strip()

                                existing_value = self.stats_dictionaries[STATS_TMUS].get(tmu, 0)
                                self.stats_dictionaries[STATS_TMUS][tmu] = existing_value + 1

                            elif GLIDE_DEPTH_BUFFER_MODE_CALL in call:
                                logger.debug(f'Found depth buffer mode on line {trace_line_counter}')

                                depth_buffer_mode_start = trace_line.find(GLIDE_DEPTH_BUFFER_MODE_IDENTIFIER) + GLIDE_DEPTH_BUFFER_MODE_IDENTIFIER_LENGTH
                                depth_buffer_mode = trace_line[depth_buffer_mode_start:trace_line.find(GLIDE_DEPTH_BUFFER_MODE_IDENTIFIER_END,
                                                                                                       depth_buffer_mode_start)].strip()

                                existing_value = self.stats_dictionaries[STATS_DEPTH_BUFFER_MODES].get(depth_buffer_mode, 0)
                                self.stats_dictionaries[STATS_DEPTH_BUFFER_MODES][depth_buffer_mode] = existing_value + 1

                            elif GLIDE_LFB_CALL in call or GLIDE_LFB_CALL2 in call or GLIDE_LFB_CALL3 in call or GLIDE_LFB_CALL4 in call:
                                if GLIDE_LFB_CALL in call or GLIDE_LFB_CALL2 in call or GLIDE_LFB_CALL3 in call:
                                    logger.debug(f'Found LFB write modes on line {trace_line_counter}')

                                    if GLIDE_LFB_CALL in call:
                                        lfb_format_start = trace_line.find(GLIDE_LFB_WRITE_MODE_IDENTIFIER) + GLIDE_LFB_WRITE_MODE_IDENTIFIER_LENGTH
                                    elif GLIDE_LFB_CALL2 in call:
                                        lfb_format_start = trace_line.find(GLIDE_LFB_WRITE_MODE_IDENTIFIER2) + GLIDE_LFB_WRITE_MODE_IDENTIFIER2_LENGTH
                                    elif GLIDE_LFB_CALL3 in call:
                                        lfb_format_start = trace_line.find(GLIDE_LFB_WRITE_MODE_IDENTIFIER3) + GLIDE_LFB_WRITE_MODE_IDENTIFIER3_LENGTH

                                    lfb_format = trace_line[lfb_format_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                            lfb_format_start)].strip()

                                    existing_value = self.stats_dictionaries[STATS_LFB_WRITE_MODES].get(lfb_format, 0)
                                    self.stats_dictionaries[STATS_LFB_WRITE_MODES][lfb_format] = existing_value + 1

                                if GLIDE_LFB_CALL2 in call or GLIDE_LFB_CALL3 in call or GLIDE_LFB_CALL4 in call:
                                    logger.debug(f'Found buffer types on line {trace_line_counter}')

                                    if GLIDE_LFB_CALL2 in call:
                                        buffer_type_start = trace_line.find(GLIDE_BUFFER_TYPE_IDENTIFIER) + GLIDE_BUFFER_TYPE_IDENTIFIER_LENGTH
                                    elif GLIDE_LFB_CALL3 in call:
                                        buffer_type_start = trace_line.find(GLIDE_BUFFER_TYPE_IDENTIFIER2) + GLIDE_BUFFER_TYPE_IDENTIFIER2_LENGTH
                                    elif GLIDE_LFB_CALL4 in call:
                                        buffer_type_start = trace_line.find(GLIDE_BUFFER_TYPE_IDENTIFIER3) + GLIDE_BUFFER_TYPE_IDENTIFIER3_LENGTH

                                    buffer_type = trace_line[buffer_type_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                               buffer_type_start)].strip()

                                    existing_value = self.stats_dictionaries[STATS_BUFFER_TYPES].get(buffer_type, 0)
                                    self.stats_dictionaries[STATS_BUFFER_TYPES][buffer_type] = existing_value + 1

                            if self.api == 'Glide1x' or self.api == 'Glide2x':
                                if GLIDE_HINTS_CALL in call:
                                    logger.debug(f'Found hints on line {trace_line_counter}')

                                    if GLIDE_HINTS_SKIP_IDENTIFIER not in trace_line:
                                        hints_start = trace_line.find(GLIDE_HINTS_IDENTIFIER) + GLIDE_HINTS_IDENTIFIER_LENGTH
                                        hints = trace_line[hints_start:trace_line.find(GLIDE_HINTS_IDENTIFIER_END,
                                                                                    hints_start)].strip()

                                        hints = hints.split(GLIDE_HINTS_SPLIT_DELIMITER)

                                        for hint in hints:
                                            hint_stripped = hint.strip()
                                            existing_value = self.stats_dictionaries[STATS_HINTS].get(hint_stripped, 0)
                                            self.stats_dictionaries[STATS_HINTS][hint_stripped] = existing_value + 1

                            elif self.api == 'Glide3x':
                                if GLIDE_VERTEX_LAYOUT_CALL in call:
                                    logger.debug(f'Found vertex layouts on line {trace_line_counter}')

                                    if GLIDE_VERTEX_LAYOUT_SKIP_IDENTIFIER not in trace_line:
                                        vertex_layout_start = trace_line.find(GLIDE_VERTEX_LAYOUT_IDENTIFIER) + GLIDE_VERTEX_LAYOUT_IDENTIFIER_LENGTH
                                        vertex_layout = trace_line[vertex_layout_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                       vertex_layout_start)].strip()

                                        existing_value = self.stats_dictionaries[STATS_VERTEX_LAYOUTS].get(vertex_layout, 0)
                                        self.stats_dictionaries[STATS_VERTEX_LAYOUTS][vertex_layout] = existing_value + 1

                                elif GLIDE_COORDINATE_SPACE_CALL in call:
                                    logger.debug(f'Found coordinate spaces on line {trace_line_counter}')

                                    coordinate_space_start = trace_line.find(GLIDE_COORDINATE_SPACE_IDENTIFIER) + GLIDE_COORDINATE_SPACE_IDENTIFIER_LENGTH
                                    coordinate_space = trace_line[coordinate_space_start:trace_line.find(GLIDE_COORDINATE_SPACE_IDENTIFIER_END,
                                                                                                         coordinate_space_start)].strip()

                                    existing_value = self.stats_dictionaries[STATS_COORDINATE_SPACES].get(coordinate_space, 0)
                                    self.stats_dictionaries[STATS_COORDINATE_SPACES][coordinate_space] = existing_value + 1

                        elif self.api == 'D3D7' or self.api == 'D3D6' or self.api == 'D3D5' or self.api == 'D3D3':
                            if COOPERATIVE_LEVEL_FLAGS_CALL in call:
                                logger.debug(f'Found cooperative level flags on line {trace_line_counter}')

                                cooperative_level_flags_start = trace_line.find(COOPERATIVE_LEVEL_FLAGS_IDENTIFIER) + COOPERATIVE_LEVEL_FLAGS_IDENTIFIER_LENGTH
                                cooperative_level_flags = trace_line[cooperative_level_flags_start:trace_line.find(COOPERATIVE_LEVEL_FLAGS_IDENTIFIER_END,
                                                                                                                   cooperative_level_flags_start)].strip()
                                cooperative_level_flags = cooperative_level_flags.split(COOPERATIVE_LEVEL_FLAGS_SPLIT_DELIMITER)

                                for cooperative_level_flag in cooperative_level_flags:
                                    cooperative_level_flag_stripped = cooperative_level_flag.strip()
                                    existing_value = self.stats_dictionaries[STATS_COOPERATIVE_LEVEL_FLAGS].get(cooperative_level_flag_stripped, 0)
                                    self.stats_dictionaries[STATS_COOPERATIVE_LEVEL_FLAGS][cooperative_level_flag_stripped] = existing_value + 1

                            elif SURFACE_CAPS_CALL in call:
                                logger.debug(f'Found surface caps and pixel format flags on line {trace_line_counter}')

                                # dwCaps
                                if SURFACE_CAPS_SKIP_IDENTIFIER not in trace_line:
                                    surface_caps_start = trace_line.find(SURFACE_CAPS_IDENTIFIER) + SURFACE_CAPS_IDENTIFIER_LENGTH
                                    surface_caps = trace_line[surface_caps_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                 surface_caps_start)].strip()
                                    surface_caps = surface_caps.split(SURFACE_CAPS_SPLIT_DELIMITER)

                                    for surface_cap in surface_caps:
                                        # IDirectDraw::CreateSurface and IDirectDraw2::CreateSurface calls
                                        # will have a dwCaps field which will end in '}}', so strip that out
                                        surface_cap_stripped = surface_cap.replace('}}', '').strip()
                                        existing_value = self.stats_dictionaries[STATS_SURFACE_CAPS].get(surface_cap_stripped, 0)
                                        self.stats_dictionaries[STATS_SURFACE_CAPS][surface_cap_stripped] = existing_value + 1

                                # dwCaps2
                                if SURFACE_CAPS2_SKIP_IDENTIFIER not in trace_line:
                                    surface_caps2_start = trace_line.find(SURFACE_CAPS2_IDENTIFIER)

                                    # IDirectDraw::CreateSurface and IDirectDraw2::CreateSurface calls
                                    # won't have a dwCaps2 field at all in ddsCaps, only dwCaps
                                    if surface_caps2_start != -1:
                                        surface_caps2_start += SURFACE_CAPS2_IDENTIFIER_LENGTH
                                        surface_caps2 = trace_line[surface_caps2_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                    surface_caps2_start)].strip()
                                        surface_caps2 = surface_caps2.split(SURFACE_CAPS_SPLIT_DELIMITER)

                                        for surface_cap2 in surface_caps2:
                                            surface_cap2_stripped = surface_cap2.strip()
                                            existing_value = self.stats_dictionaries[STATS_SURFACE_CAPS].get(surface_cap2_stripped, 0)
                                            self.stats_dictionaries[STATS_SURFACE_CAPS][surface_cap2_stripped] = existing_value + 1

                                # ddpfPixelFormat
                                if PIXEL_FORMAT_IDENTIFIER in trace_line and PIXEL_FORMAT_SKIP_IDENTIFIER not in trace_line:
                                    pixel_formats_start = trace_line.rfind(PIXEL_FORMAT_FLAGS_IDENTIFIER) + PIXEL_FORMAT_FLAGS_IDENTIFIER_LENGTH
                                    pixel_formats = trace_line[pixel_formats_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                   pixel_formats_start)].strip()
                                    if pixel_formats != PIXEL_FORMAT_FLAGS_SKIP_VALUE:
                                        pixel_formats = pixel_formats.split(PIXEL_FORMAT_FLAGS_DELIMITER)

                                        for pixel_format in pixel_formats:
                                            pixel_format_stripped = pixel_format.strip()
                                            if not pixel_format_stripped.startswith('0x'):
                                                existing_value = self.stats_dictionaries[STATS_PIXEL_FORMATS].get(pixel_format_stripped, 0)
                                                self.stats_dictionaries[STATS_PIXEL_FORMATS][pixel_format_stripped] = existing_value + 1
                                            elif pixel_format_stripped not in PIXEL_FORMAT_KNOWN_BOGUS_VALUES:
                                                logger.warning(f'Detected an unhandled pixel format flag: {pixel_format}')

                                        if PIXEL_FORMAT_FOURCC_FLAG in trace_line:
                                            pixel_format_fourcc_start = trace_line.find(PIXEL_FORMAT_IDENTIFIER_FOURCC) + PIXEL_FORMAT_IDENTIFIER_FOURCC_LENGTH
                                            pixel_format_fourcc = trace_line[pixel_format_fourcc_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                                    pixel_format_fourcc_start)].strip()
                                            # in some rare cases we might get an enumeration ending with a FOURCC
                                            pixel_format_fourcc = pixel_format_fourcc.replace('}', '')

                                            if pixel_format_fourcc.startswith('0x'):
                                                if pixel_format_fourcc != PIXEL_FORMAT_FOURCC_SKIP_VALUE_HEX:
                                                    try:
                                                        pixel_format_fourcc_decoded = int(pixel_format_fourcc, 16).to_bytes(4, 'little').decode('ascii')
                                                        if pixel_format_fourcc_decoded in DDRAW_FOURCC_FORMATS.values():
                                                            logger.debug(f'Found FOURCC on line {trace_line_counter}')

                                                            pixel_format_fourcc_decoded = ''.join((PIXEL_FORMAT_PREFIX, pixel_format_fourcc_decoded))

                                                            existing_value = self.stats_dictionaries[STATS_FORMATS].get(pixel_format_fourcc_decoded, 0)
                                                            self.stats_dictionaries[STATS_FORMATS][pixel_format_fourcc_decoded] = existing_value + 1
                                                        elif pixel_format_fourcc not in PIXEL_FORMAT_KNOWN_BOGUS_FOURCC_VALUES:
                                                            logger.warning(f'Detected an unhandled FOURCC: {pixel_format_fourcc}')
                                                    except ValueError:
                                                        logger.warning(f'Detected an unparsable FOURCC: {pixel_format_fourcc}')

                                            elif pixel_format_fourcc.isdigit():
                                                if pixel_format_fourcc in DDRAW_FOURCC_FORMATS.keys():
                                                    logger.debug(f'Found FOURCC on line {trace_line_counter}')

                                                    pixel_format_fourcc_lookup = DDRAW_FOURCC_FORMATS[pixel_format_fourcc]
                                                    pixel_format_fourcc_decoded = ''.join((PIXEL_FORMAT_PREFIX, pixel_format_fourcc_lookup))
                                                    existing_value = self.stats_dictionaries[STATS_FORMATS].get(pixel_format_fourcc_decoded, 0)
                                                    self.stats_dictionaries[STATS_FORMATS][pixel_format_fourcc_decoded] = existing_value + 1

                                                elif pixel_format_fourcc != PIXEL_FORMAT_FOURCC_SKIP_VALUE:
                                                    logger.warning(f'Detected an unhandled FOURCC: {pixel_format_fourcc}')

                                            # 0x can be found later in a decoded string, so make sure it's not present
                                            elif pixel_format_fourcc.find('0x') == -1:
                                                logger.debug(f'Found FOURCC on line {trace_line_counter}')

                                                pixel_format_fourcc_stripped = pixel_format_fourcc.strip()
                                                existing_value = self.stats_dictionaries[STATS_FORMATS].get(pixel_format_fourcc_stripped, 0)
                                                self.stats_dictionaries[STATS_FORMATS][pixel_format_fourcc_stripped] = existing_value + 1

                                            else:
                                                logger.warning(f'Detected an unparsable FOURCC: {pixel_format_fourcc}')

                            elif FLIP_FLAGS_CALL in call and FLIP_TO_GDI_CALL not in call:
                                logger.debug(f'Found flip flags on line {trace_line_counter}')

                                if FLIP_FLAGS_SKIP_IDENTIFIER not in trace_line:
                                    flip_flags_start = trace_line.find(FLIP_FLAGS_IDENTIFIER) + FLIP_FLAGS_IDENTIFIER_LENGTH
                                    flip_flags = trace_line[flip_flags_start:trace_line.find(FLIP_FLAGS_IDENTIFIER_END,
                                                                                             flip_flags_start)].strip()
                                    flip_flags = flip_flags.split(FLIP_FLAGS_SPLIT_DELIMITER)

                                    for flip_flag in flip_flags:
                                        flip_flag_stripped = flip_flag.strip()
                                        existing_value = self.stats_dictionaries[STATS_FLIP_FLAGS].get(flip_flag_stripped, 0)
                                        self.stats_dictionaries[STATS_FLIP_FLAGS][flip_flag_stripped] = existing_value + 1

                            elif LOCK_FLAGS_CALL_DDRAW in call:
                                logger.debug(f'Found lock flags on line {trace_line_counter}')

                                # IDirectDrawSurface7::Lock actually has two sets of dwFlags, with the latter
                                # being the one related to the actual locks, and what we are interested in
                                if LOCK_FLAGS_SKIP_IDENTIFIER_DDRAW not in trace_line:
                                    lock_flags_start = trace_line.rfind(LOCK_FLAGS_IDENTIFIER_DDRAW) + LOCK_FLAGS_IDENTIFIER_DDRAW_LENGTH
                                    lock_flags = trace_line[lock_flags_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                             lock_flags_start)].strip()

                                    lock_flags = lock_flags.split(LOCK_FLAGS_SPLIT_DELIMITER_DDRAW)

                                    for lock_flag in lock_flags:
                                        lock_flag_stripped = lock_flag.strip()

                                        # Praetorians sets several bogus lock values (not part of the enum)
                                        if lock_flag_stripped.startswith(LOCK_FLAGS_VALUE_IDENTIFIER_DDRAW):
                                            existing_value = self.stats_dictionaries[STATS_LOCK_FLAGS].get(lock_flag_stripped, 0)
                                            self.stats_dictionaries[STATS_LOCK_FLAGS][lock_flag_stripped] = existing_value + 1

                            if self.api != 'D3D7':
                                if LIGHT_TYPE_CALL in call and LIGHT_TYPE_CALL_SKIP not in call:
                                    logger.debug(f'Found light type on line {trace_line_counter}')

                                    light_type_start = trace_line.find(LIGHT_TYPE_IDENTIFIER2) + LIGHT_TYPE_IDENTIFIER2_LENGTH
                                    light_type = trace_line[light_type_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                             light_type_start)].strip()

                                    existing_value = self.stats_dictionaries[STATS_LIGHT_TYPES].get(light_type, 0)
                                    self.stats_dictionaries[STATS_LIGHT_TYPES][light_type] = existing_value + 1

                                elif execute_buffer_dump_line:
                                    logger.debug(f'Found execute buffer content on line {trace_line_counter}')

                                    # Multiple execute buffer operation codes can be included in the same execute buffer dump
                                    execute_buffer_opcode_start = trace_line.find(EXECUTE_BUFFER_OPCODE_IDENTIFIER)
                                    while execute_buffer_opcode_start != -1:
                                        execute_buffer_opcode = trace_line[execute_buffer_opcode_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                                       execute_buffer_opcode_start)].strip()

                                        existing_value = self.stats_dictionaries[STATS_EXECUTE_BUFFER_OPCODES].get(execute_buffer_opcode, 0)
                                        self.stats_dictionaries[STATS_EXECUTE_BUFFER_OPCODES][execute_buffer_opcode] = existing_value + 1

                                        execute_buffer_opcode_start = trace_line.find(EXECUTE_BUFFER_OPCODE_IDENTIFIER,
                                                                                      execute_buffer_opcode_start + EXECUTE_BUFFER_OPCODE_IDENTIFIER_LENGTH)

                                    # Multiple process vertices flags can be included in the same execute buffer dump
                                    process_vertices_flags_start = trace_line.find(PROCESS_VERTICES_FLAGS_IDENTIFIER_EB)
                                    while process_vertices_flags_start != -1:
                                        process_vertices_flags_end = trace_line.find(API_ENTRY_VALUE_DELIMITER, process_vertices_flags_start)
                                        process_vertices_flags = trace_line[process_vertices_flags_start:process_vertices_flags_end].strip()

                                        process_vertices_flags_actual = process_vertices_flags.split(PROCESS_VERTICES_FLAGS_EB_SPLIT_DELIMITER)

                                        for process_vertices_flag in process_vertices_flags_actual:
                                            process_vertices_flag_stripped = process_vertices_flag.strip()
                                            existing_value = self.stats_dictionaries[STATS_PROCESS_VERTICES_FLAGS].get(process_vertices_flag_stripped, 0)
                                            self.stats_dictionaries[STATS_PROCESS_VERTICES_FLAGS][process_vertices_flag_stripped] = existing_value + 1

                                        process_vertices_flags_start = trace_line.find(PROCESS_VERTICES_FLAGS_IDENTIFIER_EB, process_vertices_flags_end)

                                    # Multiple render states can be included in the same execute buffer dump
                                    render_state_start = trace_line.find(RENDER_STATES_IDENTIFIER_DDRAW)
                                    while render_state_start != -1:
                                        render_state = trace_line[render_state_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                     render_state_start)].strip()

                                        existing_value = self.stats_dictionaries[STATS_RENDER_STATES].get(render_state, 0)
                                        self.stats_dictionaries[STATS_RENDER_STATES][render_state] = existing_value + 1

                                        render_state_start = trace_line.find(RENDER_STATES_IDENTIFIER_DDRAW,
                                                                             render_state_start + RENDER_STATES_IDENTIFIER_DDRAW_LENGTH)

                            if self.api == 'D3D7' or self.api == 'D3D6' or self.api == 'D3D5':
                                if DEVICE_CREATION_CALL_DDRAW in call:
                                    logger.debug(f'Found device type flags on line {trace_line_counter}')

                                    device_type_start = trace_line.find(DEVICE_TYPE_IDENTIFIER_DDRAW) + DEVICE_TYPE_IDENTIFIER_DDRAW_LENGTH
                                    device_type = trace_line[device_type_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                               device_type_start)].strip()

                                    if device_type not in DEVICE_TYPE_SKIP_IDENTIFIERS_DDRAW:
                                        existing_value = self.stats_dictionaries[STATS_DEVICE_TYPES].get(device_type, 0)
                                        self.stats_dictionaries[STATS_DEVICE_TYPES][device_type] = existing_value + 1

                                elif RENDER_STATES_CALL_DDRAW in call:
                                    logger.debug(f'Found render states on line {trace_line_counter}')

                                    render_state_start = trace_line.find(RENDER_STATES_IDENTIFIER_DDRAW)
                                    if render_state_start != -1:
                                        render_state = trace_line[render_state_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                     render_state_start)].strip()

                                        existing_value = self.stats_dictionaries[STATS_RENDER_STATES].get(render_state, 0)
                                        self.stats_dictionaries[STATS_RENDER_STATES][render_state] = existing_value + 1

                                        if render_state == TEXTURE_MAP_BLEND_MODE_VALUE:
                                            texture_map_mode_start = trace_line.find(TEXTURE_MAP_BLEND_MODE_IDENTIFIER) + TEXTURE_MAP_BLEND_MODE_IDENTIFIER_LENGTH
                                            texture_map_mode = trace_line[texture_map_mode_start:trace_line.find(TEXTURE_MAP_BLEND_MODE_END,
                                                                                                                 texture_map_mode_start)].strip()

                                            # apitrace may not do the conversion, so we'll have to do it ourselves
                                            texture_map_mode_converted = self.ddraw_texture_map_mode(texture_map_mode)
                                            if texture_map_mode_converted is not None:
                                                texture_map_mode = texture_map_mode_converted

                                            # work around an older apitrace bug which decoded values to D3DBLEND_
                                            if texture_map_mode is not None and not texture_map_mode.startswith('D3DBLEND_'):
                                                existing_value = self.stats_dictionaries[STATS_TEXTURE_MAP_MODES].get(texture_map_mode, 0)
                                                self.stats_dictionaries[STATS_TEXTURE_MAP_MODES][texture_map_mode] = existing_value + 1

                                elif DRAW_FLAGS_CALL in call:
                                    logger.debug(f'Found draw flags on line {trace_line_counter}')

                                    if DRAW_FLAGS_SKIP_IDENTIFIER not in trace_line:
                                        draw_flags_start = trace_line.find(DRAW_FLAGS_IDENTIFIER) + DRAW_FLAGS_IDENTIFIER_LENGTH
                                        draw_flags = trace_line[draw_flags_start:trace_line.find(DRAW_FLAGS_IDENTIFIER_END,
                                                                                                    draw_flags_start)].strip()

                                        draw_flags_actual = []
                                        try:
                                            # apitrace may not do the conversion, so we'll have to do it ourselves
                                            draw_flags = int(draw_flags)

                                            if draw_flags & D3DDP_WAIT:
                                                draw_flags_actual.append('D3DDP_WAIT')
                                            if draw_flags & D3DDP_OUTOFORDER:
                                                draw_flags_actual.append('D3DDP_OUTOFORDER')
                                            if draw_flags & D3DDP_DONOTCLIP:
                                                draw_flags_actual.append('D3DDP_DONOTCLIP')
                                            if draw_flags & D3DDP_DONOTUPDATEEXTENTS:
                                                draw_flags_actual.append('D3DDP_DONOTUPDATEEXTENTS')
                                            if draw_flags & D3DDP_DONOTLIGHT:
                                                draw_flags_actual.append('D3DDP_DONOTLIGHT')

                                        except ValueError:
                                            draw_flags_actual = draw_flags.split(DRAW_FLAGS_SPLIT_DELIMITER)

                                        for draw_flag in draw_flags_actual:
                                            draw_flag_stripped = draw_flag.strip()
                                            existing_value = self.stats_dictionaries[STATS_DRAW_FLAGS].get(draw_flag_stripped, 0)
                                            self.stats_dictionaries[STATS_DRAW_FLAGS][draw_flag_stripped] = existing_value + 1

                                if self.api == 'D3D7' or self.api == 'D3D6':
                                    if PROCESS_VERTICES_FLAGS_CALL in call:
                                        logger.debug(f'Found process vertices flags on line {trace_line_counter}')

                                        # we call these flags as well, but they are actually the opcodes
                                        if PROCESS_VERTICES_FLAGS_SKIP_IDENTIFIER not in trace_line:
                                            process_vertices_flags_start = trace_line.find(PROCESS_VERTICES_FLAGS_IDENTIFIER) + PROCESS_VERTICES_FLAGS_IDENTIFIER_LENGTH
                                            process_vertices_flags = trace_line[process_vertices_flags_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                                            process_vertices_flags_start)].strip()

                                            process_vertices_flags_actual = []
                                            try:
                                                # apitrace may not do the conversion, so we'll have to do it ourselves
                                                process_vertices_flags = int(process_vertices_flags)

                                                if process_vertices_flags & D3DVOP_TRANSFORM:
                                                    process_vertices_flags_actual.append('D3DVOP_TRANSFORM')
                                                if process_vertices_flags & D3DVOP_CLIP:
                                                    process_vertices_flags_actual.append('D3DVOP_CLIP')
                                                if process_vertices_flags & D3DVOP_EXTENTS:
                                                    process_vertices_flags_actual.append('D3DVOP_EXTENTS')
                                                if process_vertices_flags & D3DVOP_LIGHT:
                                                    process_vertices_flags_actual.append('D3DVOP_LIGHT')

                                            except ValueError:
                                                process_vertices_flags_actual = process_vertices_flags.split(PROCESS_VERTICES_FLAGS_SPLIT_DELIMITER)

                                            for process_vertices_flag in process_vertices_flags_actual:
                                                process_vertices_flag_stripped = process_vertices_flag.strip()
                                                existing_value = self.stats_dictionaries[STATS_PROCESS_VERTICES_FLAGS].get(process_vertices_flag_stripped, 0)
                                                self.stats_dictionaries[STATS_PROCESS_VERTICES_FLAGS][process_vertices_flag_stripped] = existing_value + 1

                                        # these are the actual process vertices flags
                                        if PROCESS_VERTICES_FLAGS_SKIP_IDENTIFIER2 not in trace_line:
                                            process_vertices_flags_start = trace_line.find(PROCESS_VERTICES_FLAGS_IDENTIFIER2) + PROCESS_VERTICES_FLAGS_IDENTIFIER2_LENGTH
                                            process_vertices_flag = trace_line[process_vertices_flags_start:trace_line.find(PROCESS_VERTICES_FLAGS_IDENTIFIER2_END,
                                                                                                                            process_vertices_flags_start)].strip()

                                            existing_value = self.stats_dictionaries[STATS_PROCESS_VERTICES_FLAGS].get(process_vertices_flag, 0)
                                            self.stats_dictionaries[STATS_PROCESS_VERTICES_FLAGS][process_vertices_flag] = existing_value + 1

                                    elif VERTEX_BUFFER_CAPS_CALL in call:
                                        logger.debug(f'Found vertex buffer caps on line {trace_line_counter}')

                                        if VERTEX_BUFFER_CAPS_SKIP_IDENTIFIER not in trace_line:
                                            vertex_buffer_caps_start = trace_line.find(VERTEX_BUFFER_CAPS_IDENTIFIER) + VERTEX_BUFFER_CAPS_IDENTIFIER_LENGTH
                                            vertex_buffer_caps = trace_line[vertex_buffer_caps_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                                    vertex_buffer_caps_start)].strip()

                                            vertex_buffer_caps_actual = []
                                            try:
                                                # apitrace may not do the conversion, so we'll have to do it ourselves
                                                vertex_buffer_caps = int(vertex_buffer_caps)

                                                if vertex_buffer_caps & D3DVBCAPS_SYSTEMMEMORY:
                                                    vertex_buffer_caps_actual.append('D3DVBCAPS_SYSTEMMEMORY')
                                                if vertex_buffer_caps & D3DVBCAPS_WRITEONLY:
                                                    vertex_buffer_caps_actual.append('D3DVBCAPS_WRITEONLY')
                                                if vertex_buffer_caps & D3DVBCAPS_OPTIMIZED:
                                                    vertex_buffer_caps_actual.append('D3DVBCAPS_OPTIMIZED')
                                                if vertex_buffer_caps & D3DVBCAPS_DONOTCLIP:
                                                    vertex_buffer_caps_actual.append('D3DVBCAPS_DONOTCLIP')

                                            except ValueError:
                                                vertex_buffer_caps_actual = vertex_buffer_caps.split(VERTEX_BUFFER_CAPS_SPLIT_DELIMITER)

                                            for vertex_buffer_cap in vertex_buffer_caps_actual:
                                                vertex_buffer_cap_stripped = vertex_buffer_cap.strip()
                                                existing_value = self.stats_dictionaries[STATS_VERTEX_BUFFER_CAPS].get(vertex_buffer_cap_stripped, 0)
                                                self.stats_dictionaries[STATS_VERTEX_BUFFER_CAPS][vertex_buffer_cap_stripped] = existing_value + 1

                                    elif TEXTURE_STAGE_TYPE_CALL in call:
                                        logger.debug(f'Found texture stage state on line {trace_line_counter}')

                                        texture_stage_type_start = trace_line.find(TEXTURE_STAGE_TYPE_IDENTIFIER_DDRAW) + TEXTURE_STAGE_TYPE_IDENTIFIER_DDRAW_LENGTH
                                        texture_stage_type = trace_line[texture_stage_type_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                                texture_stage_type_start)].strip()

                                        existing_value = self.stats_dictionaries[STATS_TEXTURE_STAGE_TYPES].get(texture_stage_type, 0)
                                        self.stats_dictionaries[STATS_TEXTURE_STAGE_TYPES][texture_stage_type] = existing_value + 1

                                        texture_stage_state_start = trace_line.find(TEXTURE_STAGE_STATE_IDENTIFIER_DDRAW) + TEXTURE_STAGE_STATE_IDENTIFIER_DDRAW_LENGTH
                                        texture_stage_states = trace_line[texture_stage_state_start:trace_line.find(TEXTURE_STAGE_STATE_IDENTIFIER_END,
                                                                                                                    texture_stage_state_start)].strip()
                                        # Some texture stage state values can be a mix of flags, though it is rare
                                        texture_stage_states = texture_stage_states.split(TEXTURE_STATE_STATE_SPLIT_DELIMITER)

                                        for texture_stage_state in texture_stage_states:
                                            texture_stage_state_stripped = texture_stage_state.strip()
                                            # There are some stage states with simple numeric values, skip those
                                            if texture_stage_state_stripped.startswith(TEXTURE_STAGE_STATE_VALUE_IDENTIFIER):
                                                existing_value = self.stats_dictionaries[STATS_TEXTURE_STAGE_STATES].get(texture_stage_state_stripped, 0)
                                                self.stats_dictionaries[STATS_TEXTURE_STAGE_STATES][texture_stage_state_stripped] = existing_value + 1

                                    if self.api == 'D3D7':
                                        # Identical to its later D3D8/9 counterpart, but different from earlier D3D APIs
                                        if LIGHT_TYPE_CALL in call:
                                            logger.debug(f'Found light type on line {trace_line_counter}')

                                            light_type_start = trace_line.find(LIGHT_TYPE_IDENTIFIER) + LIGHT_TYPE_IDENTIFIER_LENGTH
                                            light_type = trace_line[light_type_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                    light_type_start)].strip()

                                            existing_value = self.stats_dictionaries[STATS_LIGHT_TYPES].get(light_type, 0)
                                            self.stats_dictionaries[STATS_LIGHT_TYPES][light_type] = existing_value + 1

                            # if self.api == 'D3D3' only branch, basically
                            elif DEVICE_CREATION_CALL_D3D3 in call:
                                logger.debug(f'Found D3D3 device type flags on line {trace_line_counter}')

                                device_type_start = trace_line.find(DEVICE_TYPE_IDENTIFIER_D3D3) + DEVICE_TYPE_IDENTIFIER_D3D3_LENGTH
                                device_type = trace_line[device_type_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                           device_type_start)].strip()

                                # D3D3 uses a limited number of IIDs to create a device from a surface object
                                if device_type in DEVICE_TYPE_VALUES_D3D3:
                                    existing_value = self.stats_dictionaries[STATS_DEVICE_TYPES].get(device_type, 0)
                                    self.stats_dictionaries[STATS_DEVICE_TYPES][device_type] = existing_value + 1

                        elif self.api == 'D3D8' or self.api == 'D3D9Ex' or self.api == 'D3D9':
                            if CHECK_DEVICE_FORMAT_CALL in call:
                                check_device_format_start = trace_line.find(CHECK_DEVICE_FORMAT_IDENTIFIER) + CHECK_DEVICE_FORMAT_IDENTIFIER_LENGTH
                                check_device_format_value = trace_line[check_device_format_start:trace_line.find(CHECK_DEVICE_FORMAT_IDENTIFIER_END,
                                                                                                                 check_device_format_start)].strip()

                                # decoded D3DFORMAT values (for regular CheckDeviceFormat queries) should be skipped
                                if check_device_format_value.isdigit():
                                    logger.debug(f'CheckDeviceFormat call with numeric format value: {check_device_format_value}')

                                    check_device_format_value_int = int(check_device_format_value)

                                    if check_device_format_value in VENDOR_HACK_VALUES.keys():
                                        logger.debug(f'Found vendor hack check on line {trace_line_counter}')
                                        vendor_hack_format_value_lookup = VENDOR_HACK_VALUES[check_device_format_value]
                                        vendor_hack_format_value_decoded = ''.join((CHECK_DEVICE_FORMAT_IDENTIFIER, vendor_hack_format_value_lookup))

                                        existing_value = self.stats_dictionaries[STATS_VENDOR_HACK_CHECKS].get(vendor_hack_format_value_decoded, 0)
                                        self.stats_dictionaries[STATS_VENDOR_HACK_CHECKS][vendor_hack_format_value_decoded] = existing_value + 1
                                    elif check_device_format_value_int > 0:
                                        potential_vendor_hack_format_value = self.detect_potential_vendor_hack(check_device_format_value_int, trace_line)

                                        if potential_vendor_hack_format_value is not None and potential_vendor_hack_format_value not in KNOWN_FOURCC_FORMATS:
                                            logger.warning(f'Detected a check for a FOURCC/potential vendor hack value: {potential_vendor_hack_format_value}')

                            elif DEVICE_CREATION_CALL in call:
                                logger.debug(f'Found device type, behavior flags and present parameters on line {trace_line_counter}')

                                device_type_start = trace_line.find(DEVICE_TYPE_IDENTIFIER) + DEVICE_TYPE_IDENTIFIER_LENGTH
                                device_type = trace_line[device_type_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                           device_type_start)].strip()

                                existing_value = self.stats_dictionaries[STATS_DEVICE_TYPES].get(device_type, 0)
                                self.stats_dictionaries[STATS_DEVICE_TYPES][device_type] = existing_value + 1

                                behavior_flags_start = trace_line.find(BEHAVIOR_FLAGS_IDENTIFIER) + BEHAVIOR_FLAGS_IDENTIFIER_LENGTH
                                behavior_flags = trace_line[behavior_flags_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                 behavior_flags_start)].strip()
                                behavior_flags = behavior_flags.split(BEHAVIOR_FLAGS_SPLIT_DELIMITER)

                                for behavior_flag in behavior_flags:
                                    behavior_flag_stripped = behavior_flag.strip()
                                    existing_value = self.stats_dictionaries[STATS_BEHAVIOR_FLAGS].get(behavior_flag_stripped, 0)
                                    self.stats_dictionaries[STATS_BEHAVIOR_FLAGS][behavior_flag_stripped] = existing_value + 1

                                if PRESENT_PARAMETERS_SKIP_IDENTIFIER not in trace_line:
                                    if PRESENT_PARAMETER_FLAGS_SKIP_IDENTIFIER not in trace_line:
                                        present_parameter_flags_start = trace_line.find(PRESENT_PARAMETER_FLAGS_IDENTIFIER) + PRESENT_PARAMETER_FLAGS_IDENTIFIER_LENGTH
                                        present_parameter_flags = trace_line[present_parameter_flags_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                                           present_parameter_flags_start)].strip()
                                        present_parameter_flags = present_parameter_flags.split(PRESENT_PARAMETER_FLAGS_SPLIT_DELIMITER)

                                        for present_parameter_flag in present_parameter_flags:
                                            present_parameter_flag_stripped = present_parameter_flag.strip()
                                            existing_value = self.stats_dictionaries[STATS_PRESENT_PARAMETER_FLAGS].get(present_parameter_flag_stripped, 0)
                                            self.stats_dictionaries[STATS_PRESENT_PARAMETER_FLAGS][present_parameter_flag_stripped] = existing_value + 1

                                    present_parameters_start = trace_line.find(PRESENT_PARAMETERS_IDENTIFIER) + PRESENT_PARAMETERS_IDENTIFIER_LENGTH
                                    present_parameters = trace_line[present_parameters_start:trace_line.find(PRESENT_PARAMETERS_IDENTIFIER_END,
                                                                                                             present_parameters_start)].strip()
                                    present_parameters = present_parameters.split(PRESENT_PARAMETERS_SPLIT_DELIMITER)

                                    for present_parameter in present_parameters:
                                        present_parameter_stripped = present_parameter.strip()
                                        present_parameter_key, present_parameter_value = present_parameter_stripped.split(PRESENT_PARAMETERS_VALUE_SPLIT_DELIMITER)

                                        if present_parameter_key not in PRESENT_PARAMETERS_SKIPPED:
                                            existing_value = self.stats_dictionaries[STATS_PRESENT_PARAMETERS].get(present_parameter_stripped, 0)
                                            self.stats_dictionaries[STATS_PRESENT_PARAMETERS][present_parameter_stripped] = existing_value + 1

                            elif RENDER_STATES_CALL in call:
                                logger.debug(f'Found render states on line {trace_line_counter}')

                                render_state_start = trace_line.find(RENDER_STATES_IDENTIFIER) + RENDER_STATES_IDENTIFIER_LENGTH
                                render_state = trace_line[render_state_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                             render_state_start)].strip()

                                if render_state.startswith(RENDER_STATES_PREFIX):
                                    existing_value = self.stats_dictionaries[STATS_RENDER_STATES].get(render_state, 0)
                                    self.stats_dictionaries[STATS_RENDER_STATES][render_state] = existing_value + 1
                                else:
                                    logger.warn(f'Detected an invalid render state: {render_state}')

                                render_state_point_size = VENDOR_HACK_POINTSIZE in trace_line
                                render_state_adaptivetess_x = VENDOR_HACK_ADAPTIVETESS_X in trace_line
                                render_state_adaptivetess_y = VENDOR_HACK_ADAPTIVETESS_Y in trace_line

                                if render_state_point_size or render_state_adaptivetess_x or render_state_adaptivetess_y:
                                    vendor_hack_start = trace_line.find(VENDOR_HACK_IDENTIFIER) + VENDOR_HACK_IDENTIFIER_LENGTH
                                    vendor_hack_value = trace_line[vendor_hack_start:trace_line.find(VENDOR_HACK_IDENTIFIER_END,
                                                                                                     vendor_hack_start)].strip()

                                    if render_state_point_size:
                                        vendor_hack_render_state = 'D3DRS_POINTSIZE = '
                                    elif render_state_adaptivetess_x:
                                        vendor_hack_render_state = 'D3DRS_ADAPTIVETESS_X = '
                                    elif render_state_adaptivetess_y:
                                        vendor_hack_render_state = 'D3DRS_ADAPTIVETESS_Y = '

                                    vendor_hack_value_int = int(vendor_hack_value)

                                    if vendor_hack_value in VENDOR_HACK_VALUES.keys():
                                        logger.debug(f'Found vendor hack on line {trace_line_counter}')

                                        vendor_hack_value_lookup = VENDOR_HACK_VALUES[vendor_hack_value]
                                        vendor_hack_value_decoded = ''.join((vendor_hack_render_state, vendor_hack_value_lookup))
                                        existing_value = self.stats_dictionaries[STATS_VENDOR_HACKS].get(vendor_hack_value_decoded, 0)
                                        self.stats_dictionaries[STATS_VENDOR_HACKS][vendor_hack_value_decoded] = existing_value + 1
                                    elif vendor_hack_value_int > 0:
                                        potential_vendor_hack_value = self.detect_potential_vendor_hack(vendor_hack_value_int, trace_line)

                                        if potential_vendor_hack_value is not None:
                                            logger.warning(f'Detected a potential vendor hack value: {potential_vendor_hack_value}')

                            elif TEXTURE_STAGE_TYPE_CALL in call:
                                logger.debug(f'Found texture stage state on line {trace_line_counter}')

                                texture_stage_type_start = trace_line.find(TEXTURE_STAGE_TYPE_IDENTIFIER) + TEXTURE_STAGE_TYPE_IDENTIFIER_LENGTH
                                texture_stage_type = trace_line[texture_stage_type_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                         texture_stage_type_start)].strip()

                                existing_value = self.stats_dictionaries[STATS_TEXTURE_STAGE_TYPES].get(texture_stage_type, 0)
                                self.stats_dictionaries[STATS_TEXTURE_STAGE_TYPES][texture_stage_type] = existing_value + 1

                                texture_stage_state_start = trace_line.find(TEXTURE_STAGE_STATE_IDENTIFIER) + TEXTURE_STAGE_STATE_IDENTIFIER_LENGTH
                                texture_stage_states = trace_line[texture_stage_state_start:trace_line.find(TEXTURE_STAGE_STATE_IDENTIFIER_END,
                                                                                                            texture_stage_state_start)].strip()
                                # Some texture stage state values can be a mix of flags, though it is rare
                                texture_stage_states = texture_stage_states.split(TEXTURE_STATE_STATE_SPLIT_DELIMITER)

                                for texture_stage_state in texture_stage_states:
                                    texture_stage_state_stripped = texture_stage_state.strip()
                                    # There are some stage states with simple numeric values, skip those
                                    if texture_stage_state_stripped.startswith(TEXTURE_STAGE_STATE_VALUE_IDENTIFIER):
                                        existing_value = self.stats_dictionaries[STATS_TEXTURE_STAGE_STATES].get(texture_stage_state_stripped, 0)
                                        self.stats_dictionaries[STATS_TEXTURE_STAGE_STATES][texture_stage_state_stripped] = existing_value + 1

                            # D3D8 uses IDirect3DDevice8::GetInfo calls to initiate queries
                            elif self.api == 'D3D8' and QUERY_TYPE_CALL_D3D8 in call:
                                logger.debug(f'Found query type on line {trace_line_counter}')

                                query_type_start = trace_line.find(QUERY_TYPE_IDENTIFIER_D3D8) + QUERY_TYPE_IDENTIFIER_LENGTH_D3D8
                                query_type = trace_line[query_type_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                         query_type_start)].strip()

                                query_type_decoded = self.d3d8_query_type(query_type)
                                if query_type_decoded is not None:
                                    query_type = query_type_decoded

                                existing_value = self.stats_dictionaries[STATS_QUERY_TYPES].get(query_type, 0)
                                self.stats_dictionaries[STATS_QUERY_TYPES][query_type] = existing_value + 1

                            # D3D9Ex/D3D9 use IDirect3DQuery9::CreateQuery to initiate queries
                            elif (self.api == 'D3D9Ex' or self.api == 'D3D9') and QUERY_TYPE_CALL_D3D9_10_11 in call:
                                logger.debug(f'Found query type on line {trace_line_counter}')

                                query_type_start = trace_line.find(QUERY_TYPE_IDENTIFIER_D3D9) + QUERY_TYPE_IDENTIFIER_LENGTH_D3D9
                                query_type = trace_line[query_type_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                         query_type_start)].strip()

                                existing_value = self.stats_dictionaries[STATS_QUERY_TYPES].get(query_type, 0)
                                self.stats_dictionaries[STATS_QUERY_TYPES][query_type] = existing_value + 1

                            elif LOCK_FLAGS_CALL in call:
                                logger.debug(f'Found lock flags on line {trace_line_counter}')

                                if LOCK_FLAGS_SKIP_IDENTIFIER not in trace_line:
                                    lock_flags_start = trace_line.find(LOCK_FLAGS_IDENTIFIER) + LOCK_FLAGS_IDENTIFIER_LENGTH
                                    lock_flags = trace_line[lock_flags_start:trace_line.find(LOCK_FLAGS_IDENTIFIER_END,
                                                                                            lock_flags_start)].strip()

                                    lock_flags = lock_flags.split(LOCK_FLAGS_SPLIT_DELIMITER)

                                    for lock_flag in lock_flags:
                                        lock_flag_stripped = lock_flag.strip()

                                        # Mafia sets several bogus lock values (not part of the enum)
                                        if lock_flag_stripped.startswith(LOCK_FLAGS_VALUE_IDENTIFIER):
                                            existing_value = self.stats_dictionaries[STATS_LOCK_FLAGS].get(lock_flag_stripped, 0)
                                            self.stats_dictionaries[STATS_LOCK_FLAGS][lock_flag_stripped] = existing_value + 1

                            elif VERTEX_SHADER_CALL in call or PIXEL_SHADER_CALL in call:
                                logger.debug(f'Found shader on line {trace_line_counter}')

                                shader_call_disassembled = False

                                # shader dissasebly can fail, in which case apitrace will dump bytecode blobs
                                if not SHADER_NO_DISASSEMBLY_D3D8_9 in trace_line:
                                    shader_call_disassembled = True
                                else:
                                    logger.warning('Unable to parse shader version due to bytecode dump')

                                # don't do any parsing unless a shader creation call has been detected
                                if shader_call_disassembled:
                                    # D3D8 handles FVF thourgh CreateVertexShader, and there is no way to
                                    # track these otherwise, so treat them as 'vs_fvf' shader versions instead
                                    if self.api == 'D3D8' and VERTEX_SHADER_CALL in call and 'pFunction = NULL' in trace_line:
                                        shader_version = 'vs_fvf'
                                        logger.debug(f'Shader version: {shader_version}')

                                        existing_value = self.stats_dictionaries[STATS_SHADER_VERSIONS].get(shader_version, 0)
                                        self.stats_dictionaries[STATS_SHADER_VERSIONS][shader_version] = existing_value + 1

                                    else:
                                        shader_version = None

                                        shader_version_marker_char = ' '
                                        shader_version_start_offset = 0

                                        if VERTEX_SHADER_CALL in call:
                                            shader_version_start_vertex = 0

                                            # we need to skip matched combinations which don't fit within the 'vs_x_y' format
                                            while shader_version_marker_char != '_' and shader_version_start_vertex != -1:
                                                shader_version_start_vertex = trace_line.find(VERTEX_SHADER_IDENTIFIER, shader_version_start_offset)
                                                shader_version_start_offset = shader_version_start_vertex + VERTEX_SHADER_IDENTIFIER_LENGTH
                                                shader_version_marker_char = trace_line[shader_version_start_offset + 1:shader_version_start_offset + 2]

                                            if shader_version_start_vertex != -1:
                                                shader_version = trace_line[shader_version_start_vertex:shader_version_start_vertex +
                                                                                                        VERTEX_SHADER_IDENTIFIER_LENGTH +
                                                                                                        SHADER_VERSION_OFFSET]
                                        elif PIXEL_SHADER_CALL in call:
                                            shader_version_start_pixel = 0

                                            # we need to skip matched combinations which don't fit within the 'ps_x_y' format
                                            while shader_version_marker_char != '_' and shader_version_start_pixel != -1:
                                                shader_version_start_pixel = trace_line.find(PIXEL_SHADER_IDENTIFIER, shader_version_start_offset)
                                                shader_version_start_offset = shader_version_start_pixel + PIXEL_SHADER_IDENTIFIER_LENGTH
                                                shader_version_marker_char = trace_line[shader_version_start_offset + 1:shader_version_start_offset + 2]

                                            if shader_version_start_pixel != -1:
                                                shader_version = trace_line[shader_version_start_pixel:shader_version_start_pixel +
                                                                                                       PIXEL_SHADER_IDENTIFIER_LENGTH +
                                                                                                       SHADER_VERSION_OFFSET]

                                        if shader_version is not None:
                                            logger.debug(f'Shader version: {shader_version}')

                                            existing_value = self.stats_dictionaries[STATS_SHADER_VERSIONS].get(shader_version, 0)
                                            self.stats_dictionaries[STATS_SHADER_VERSIONS][shader_version] = existing_value + 1

                            elif API_ENTRY_FORMAT_BASE_CALL in call:
                                if FORMAT_IDENTIFIER in trace_line:
                                    logger.debug(f'Found format on line {trace_line_counter}')

                                    format_start = trace_line.find(FORMAT_IDENTIFIER) + FORMAT_IDENTIFIER_LENGTH
                                    format_value = trace_line[format_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                           format_start)].strip()

                                    existing_value = self.stats_dictionaries[STATS_FORMATS].get(format_value, 0)
                                    self.stats_dictionaries[STATS_FORMATS][format_value] = existing_value + 1

                                if USAGE_IDENTIFIER in trace_line:
                                    logger.debug(f'Found usage on line {trace_line_counter}')

                                    if USAGE_SKIP_IDENTIFIER not in trace_line:
                                        usage_start = trace_line.find(USAGE_IDENTIFIER) + USAGE_IDENTIFIER_LENGTH
                                        # Usually, usage values will end on a comma
                                        usage_end = trace_line.find(API_ENTRY_VALUE_DELIMITER, usage_start)
                                        # In D3D8, usage values are also included in CreateVertexShader
                                        # calls, where they sit at the end of the parameter list
                                        if usage_end == -1:
                                            usage_end = trace_line.find(USAGE_IDENTIFIER_END_D3D8, usage_start)
                                        usage_values = trace_line[usage_start:usage_end].strip()
                                        usage_values = usage_values.split(USAGE_SPLIT_DELIMITER)

                                        for usage_value in usage_values:
                                            usage_value_stripped = usage_value.strip()
                                            if usage_value_stripped.startswith(USAGE_VALUE_IDENTIFIER):
                                                existing_value = self.stats_dictionaries[STATS_USAGE].get(usage_value_stripped, 0)
                                                self.stats_dictionaries[STATS_USAGE][usage_value_stripped] = existing_value + 1

                                if POOL_IDENTIFIER in trace_line:
                                    logger.debug(f'Found pool on line {trace_line_counter}')

                                    pool_start = trace_line.find(POOL_IDENTIFIER) + POOL_IDENTIFIER_LENGTH
                                    pool_value = trace_line[pool_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                       pool_start)].strip()

                                    existing_value = self.stats_dictionaries[STATS_POOLS].get(pool_value, 0)
                                    self.stats_dictionaries[STATS_POOLS][pool_value] = existing_value + 1

                            elif LIGHT_TYPE_CALL in call:
                                logger.debug(f'Found light type on line {trace_line_counter}')

                                light_type_start = trace_line.find(LIGHT_TYPE_IDENTIFIER) + LIGHT_TYPE_IDENTIFIER_LENGTH
                                light_type = trace_line[light_type_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                         light_type_start)].strip()

                                existing_value = self.stats_dictionaries[STATS_LIGHT_TYPES].get(light_type, 0)
                                self.stats_dictionaries[STATS_LIGHT_TYPES][light_type] = existing_value + 1

                            elif PROCESS_VERTICES_FLAGS_CALL in call:
                                logger.debug(f'Found process vertices flags on line {trace_line_counter}')

                                if PROCESS_VERTICES_FLAGS_SKIP_IDENTIFIER3 not in trace_line:
                                    process_vertices_flags_start = trace_line.find(PROCESS_VERTICES_FLAGS_IDENTIFIER3) + PROCESS_VERTICES_FLAGS_IDENTIFIER3_LENGTH
                                    process_vertices_flag = trace_line[process_vertices_flags_start:trace_line.find(PROCESS_VERTICES_FLAGS_IDENTIFIER3_END,
                                                                                                                    process_vertices_flags_start)].strip()

                                    existing_value = self.stats_dictionaries[STATS_PROCESS_VERTICES_FLAGS].get(process_vertices_flag, 0)
                                    self.stats_dictionaries[STATS_PROCESS_VERTICES_FLAGS][process_vertices_flag] = existing_value + 1

                        elif self.api == 'D3D10' or self.api == 'D3D11':
                            if DEVICE_FLAGS_AND_FEATURE_LEVELS_CALL in call:
                                logger.debug(f'Found device flags and feature levels on line {trace_line_counter}')

                                if DEVICE_FLAGS_SKIP_IDENTIFIER not in trace_line:
                                    device_flags_start = trace_line.find(DEVICE_FLAGS_IDENTIFIER) + DEVICE_FLAGS_IDENTIFIER_LENGTH
                                    device_flags = trace_line[device_flags_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                 device_flags_start)].strip()
                                    device_flags = device_flags.split(DEVICE_FLAGS_SPLIT_DELIMITER)

                                    for device_flag in device_flags:
                                        device_flag_stripped = device_flag.strip()
                                        existing_value = self.stats_dictionaries[STATS_DEVICE_FLAGS].get(device_flag_stripped, 0)
                                        self.stats_dictionaries[STATS_DEVICE_FLAGS][device_flag_stripped] = existing_value + 1

                                if FEATURE_LEVELS_SKIP_IDENTIFIER not in trace_line:
                                    if FEATURE_LEVELS_IDENTIFIER in trace_line:
                                        feature_levels_start = trace_line.find(FEATURE_LEVELS_IDENTIFIER) + FEATURE_LEVELS_IDENTIFIER_LENGTH
                                        feature_levels = trace_line[feature_levels_start:trace_line.find(FEATURE_LEVELS_IDENTIFIER_END,
                                                                                                         feature_levels_start)].strip()
                                        feature_levels = feature_levels.split(API_ENTRY_VALUE_DELIMITER)

                                        for feature_level in feature_levels:
                                            feature_level_stripped = feature_level.strip()
                                            existing_value = self.stats_dictionaries[STATS_FEATURE_LEVELS].get(feature_level_stripped, 0)
                                            self.stats_dictionaries[STATS_FEATURE_LEVELS][feature_level_stripped] = existing_value + 1

                                    elif FEATURE_LEVELS_IDENTIFIER_ONE in trace_line:
                                        feature_levels_start = trace_line.find(FEATURE_LEVELS_IDENTIFIER_ONE) + FEATURE_LEVELS_IDENTIFIER_ONE_LENGTH
                                        feature_level_stripped = trace_line[feature_levels_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                                 feature_levels_start)].strip()
                                        existing_value = self.stats_dictionaries[STATS_FEATURE_LEVELS].get(feature_level_stripped, 0)
                                        self.stats_dictionaries[STATS_FEATURE_LEVELS][feature_level_stripped] = existing_value + 1

                            # need to cater for 'CreateDeviceAndSwapChain' parameters parsing too, so no elif
                            if SWAPCHAIN_PARAMETERS_CALL in call or SWAPCHAIN_DEVICE_PARAMETERS_CALL in call:
                                logger.debug(f'Found swapchain parameters on line {trace_line_counter}')

                                if SWAPCHAIN_PARAMETERS_SKIP_IDENTIFIER not in trace_line and SWAPCHAIN_PARAMETERS_SKIP_IDENTIFIER_2 not in trace_line:
                                    swapchain_parameters_position = trace_line.find(SWAPCHAIN_PARAMETERS_IDENTIFIER)
                                    swapchain_parameters_variant = SWAPCHAIN_PARAMETERS_IDENTIFIER if swapchain_parameters_position != -1 else SWAPCHAIN_PARAMETERS_IDENTIFIER_2
                                    swapchain_parameters_length_variant = SWAPCHAIN_PARAMETERS_IDENTIFIER_LENGTH if swapchain_parameters_position != -1 else SWAPCHAIN_PARAMETERS_IDENTIFIER_LENGTH_2

                                    swapchain_parameters_end_position = trace_line.find(SWAPCHAIN_PARAMETERS_IDENTIFIER_END)
                                    swapchain_parameters_end_variant = SWAPCHAIN_PARAMETERS_IDENTIFIER_END if swapchain_parameters_end_position != -1 else SWAPCHAIN_PARAMETERS_IDENTIFIER_END_2


                                    swapchain_parameters_start = trace_line.find(swapchain_parameters_variant) + swapchain_parameters_length_variant
                                    swapchain_parameters = trace_line[swapchain_parameters_start:trace_line.find(swapchain_parameters_end_variant,
                                                                                                                 swapchain_parameters_start)].strip()
                                    # we need to strip the the desc for any array flags and add split delimiters
                                    swapchain_parameters = swapchain_parameters.replace('{', SWAPCHAIN_PARAMETERS_SPLIT_DELIMITER).replace('}', SWAPCHAIN_PARAMETERS_SPLIT_DELIMITER)
                                    swapchain_parameters = swapchain_parameters.split(SWAPCHAIN_PARAMETERS_SPLIT_DELIMITER)

                                    for swapchain_parameter in swapchain_parameters:
                                        swapchain_parameter_stripped = swapchain_parameter.strip()

                                        try:
                                            swapchain_parameter_key, swapchain_parameter_value = swapchain_parameter_stripped.split(SWAPCHAIN_PARAMETERS_VALUE_SPLIT_DELIMITER, 1)

                                            if swapchain_parameter_key in SWAPCHAIN_PARAMETERS_CAPTURED:
                                                if swapchain_parameter_value != '0x0':
                                                    match swapchain_parameter_key:
                                                        case 'BufferUsage':
                                                            swapchain_buffer_usage = swapchain_parameter_value.split(SWAPCHAIN_BUFFER_USAGE_VALUE_SPLIT_DELIMITER)

                                                            for swapchain_buffer_usage_flag in swapchain_buffer_usage:
                                                                swapchian_buffer_usage_flag_stripped = swapchain_buffer_usage_flag.strip()

                                                                existing_value = self.stats_dictionaries[STATS_SWAPCHAIN_BUFFER_USAGE].get(swapchian_buffer_usage_flag_stripped, 0)
                                                                self.stats_dictionaries[STATS_SWAPCHAIN_BUFFER_USAGE][swapchian_buffer_usage_flag_stripped] = existing_value + 1

                                                        case 'Flags':
                                                            swapchain_flags = swapchain_parameter_value.split(SWAPCHAIN_FLAGS_VALUE_SPLIT_DELIMITER)

                                                            for swapchain_flag in swapchain_flags:
                                                                swapchain_flag_stripped = swapchain_flag.strip()

                                                                existing_value = self.stats_dictionaries[STATS_SWAPCHAIN_FLAGS].get(swapchain_flag_stripped, 0)
                                                                self.stats_dictionaries[STATS_SWAPCHAIN_FLAGS][swapchain_flag_stripped] = existing_value + 1

                                                        case _:
                                                            if swapchain_parameter_key == 'Count' or swapchain_parameter_key == 'Quality':
                                                                swapchain_parameter_stripped = ' '.join(('SampleDesc', swapchain_parameter_stripped))

                                                            existing_value = self.stats_dictionaries[STATS_SWAPCHAIN_PARAMETERS].get(swapchain_parameter_stripped, 0)
                                                            self.stats_dictionaries[STATS_SWAPCHAIN_PARAMETERS][swapchain_parameter_stripped] = existing_value + 1
                                        except ValueError:
                                            pass

                            elif QUERY_TYPE_CALL_D3D9_10_11 in call:
                                logger.debug(f'Found query type on line {trace_line_counter}')

                                query_type_start = trace_line.find(QUERY_TYPE_IDENTIFIER_D3D10_11) + QUERY_TYPE_IDENTIFIER_D3D10_11_LENGTH
                                query_type = trace_line[query_type_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                         query_type_start)].strip()

                                existing_value = self.stats_dictionaries[STATS_QUERY_TYPES].get(query_type, 0)
                                self.stats_dictionaries[STATS_QUERY_TYPES][query_type] = existing_value + 1

                            elif RASTIZER_STATE_CALL in call:
                                logger.debug(f'Found rastizer state on line {trace_line_counter}')

                                if RASTIZER_STATE_IDENTIFIER in trace_line:
                                    rastizer_states_start = trace_line.find(RASTIZER_STATE_IDENTIFIER) + RASTIZER_STATE_IDENTIFIER_LENGTH
                                    rastizer_states = trace_line[rastizer_states_start:trace_line.find(RASTIZER_STATE_IDENTIFIER_END,
                                                                                                       rastizer_states_start)].strip()
                                    rastizer_states = rastizer_states.split(API_ENTRY_VALUE_DELIMITER)

                                    for rastizer_state in rastizer_states:
                                        rastizer_state_stripped = rastizer_state.strip()
                                        rastizer_state_key, rastizer_state_value = rastizer_state_stripped.split(RASTIZER_STATE_VALUE_SPLIT_DELIMITER)

                                        if rastizer_state_key not in RASTIZER_STATE_SKIPPED:
                                            existing_value = self.stats_dictionaries[STATS_RASTIZER_STATES].get(rastizer_state_stripped, 0)
                                            self.stats_dictionaries[STATS_RASTIZER_STATES][rastizer_state_stripped] = existing_value + 1

                            elif BLEND_STATE_CALL in call:
                                logger.debug(f'Found blend state on line {trace_line_counter}')

                                if BLEND_STATE_IDENTIFIER in trace_line:
                                    blend_states_start = trace_line.find(BLEND_STATE_IDENTIFIER) + BLEND_STATE_IDENTIFIER_LENGTH
                                    blend_states_end = trace_line.find(BLEND_STATE_IDENTIFIER_END_D3D11, blend_states_start)

                                    # if the D3D11 end identifier is not found, look up the D3D10 end indetifier
                                    if blend_states_end == -1:
                                        blend_states_end = trace_line.find(BLEND_STATE_IDENTIFIER_END_D3D10, blend_states_start)

                                    blend_states = trace_line[blend_states_start:blend_states_end].strip()
                                    blend_states = blend_states.split(API_ENTRY_VALUE_DELIMITER)

                                    for blend_state in blend_states:
                                        blend_state_stripped = blend_state.strip()
                                        existing_value = self.stats_dictionaries[STATS_BLEND_STATES].get(blend_state_stripped, 0)
                                        self.stats_dictionaries[STATS_BLEND_STATES][blend_state_stripped] = existing_value + 1

                            elif (VERTEX_SHADER_CALL in call or PIXEL_SHADER_CALL in call or
                                  COMPUTE_SHADER_CALL in call or DOMAIN_SHADER_CALL in call or
                                  GEOMETRY_SHADER_CALL in call or HULL_SHADER_CALL in call):
                                logger.debug(f'Found shader on line {trace_line_counter}')

                                shader_call_disassembled = False

                                # shader dissasebly can fail, in which case apitrace will dump bytecode blobs
                                if not SHADER_NO_DISASSEMBLY_D3D10_11 in trace_line:
                                    shader_call_disassembled = True
                                else:
                                    logger.warning('Unable to parse shader version due to bytecode dump')

                                # don't do any parsing unless a shader creation call has been detected
                                if shader_call_disassembled:
                                    shader_version = None

                                    shader_version_marker_char = ' '
                                    shader_version_start_offset = 0

                                    if VERTEX_SHADER_CALL in call:
                                        shader_version_start_vertex = 0

                                        # we need to skip matched combinations which don't fit within the 'vs_x_y' format
                                        while shader_version_marker_char != '_' and shader_version_start_vertex != -1:
                                            shader_version_start_vertex = trace_line.find(VERTEX_SHADER_IDENTIFIER, shader_version_start_offset)
                                            shader_version_start_offset = shader_version_start_vertex + VERTEX_SHADER_IDENTIFIER_LENGTH
                                            shader_version_marker_char = trace_line[shader_version_start_offset + 1:shader_version_start_offset + 2]

                                        if shader_version_start_vertex != -1:
                                            shader_version = trace_line[shader_version_start_vertex:shader_version_start_vertex +
                                                                                                    VERTEX_SHADER_IDENTIFIER_LENGTH +
                                                                                                    SHADER_VERSION_OFFSET]

                                    elif PIXEL_SHADER_CALL in call:
                                        shader_version_start_pixel = 0

                                        # we need to skip matched combinations which don't fit within the 'ps_x_y' format
                                        while shader_version_marker_char != '_' and shader_version_start_pixel != -1:
                                            shader_version_start_pixel = trace_line.find(PIXEL_SHADER_IDENTIFIER, shader_version_start_offset)
                                            shader_version_start_offset = shader_version_start_pixel + PIXEL_SHADER_IDENTIFIER_LENGTH
                                            shader_version_marker_char = trace_line[shader_version_start_offset + 1:shader_version_start_offset + 2]

                                        if shader_version_start_pixel != -1:
                                            shader_version = trace_line[shader_version_start_pixel:shader_version_start_pixel +
                                                                                                   PIXEL_SHADER_IDENTIFIER_LENGTH +
                                                                                                   SHADER_VERSION_OFFSET]

                                    elif COMPUTE_SHADER_CALL in call:
                                        shader_version_start_compute = 0

                                        # we need to skip matched combinations which don't fit within the 'cs_x_y' format
                                        while shader_version_marker_char != '_' and shader_version_start_compute != -1:
                                            shader_version_start_compute = trace_line.find(COMPUTE_SHADER_IDENTIFIER, shader_version_start_offset)
                                            shader_version_start_offset = shader_version_start_compute + COMPUTE_SHADER_IDENTIFIER_LENGTH
                                            shader_version_marker_char = trace_line[shader_version_start_offset + 1:shader_version_start_offset + 2]

                                        if shader_version_start_compute != -1:
                                            shader_version = trace_line[shader_version_start_compute:shader_version_start_compute +
                                                                                                     COMPUTE_SHADER_IDENTIFIER_LENGTH +
                                                                                                     SHADER_VERSION_OFFSET]

                                    elif DOMAIN_SHADER_CALL in call:
                                        shader_version_start_domain = 0

                                        # we need to skip matched combinations which don't fit within the 'ds_x_y' format
                                        while shader_version_marker_char != '_' and shader_version_start_domain != -1:
                                            shader_version_start_domain = trace_line.find(DOMAIN_SHADER_IDENTIFIER, shader_version_start_offset)
                                            shader_version_start_offset = shader_version_start_domain + DOMAIN_SHADER_IDENTIFIER_LENGTH
                                            shader_version_marker_char = trace_line[shader_version_start_offset + 1:shader_version_start_offset + 2]

                                        if shader_version_start_domain != -1:
                                            shader_version = trace_line[shader_version_start_domain:shader_version_start_domain +
                                                                                                    DOMAIN_SHADER_IDENTIFIER_LENGTH +
                                                                                                    SHADER_VERSION_OFFSET]

                                    elif GEOMETRY_SHADER_CALL in call:
                                        shader_version_start_geometry = 0

                                        # we need to skip matched combinations which don't fit within the 'gs_x_y' format
                                        while shader_version_marker_char != '_' and shader_version_start_geometry != -1:
                                            shader_version_start_geometry = trace_line.find(GEOMETRY_SHADER_IDENTIFIER, shader_version_start_offset)
                                            shader_version_start_offset = shader_version_start_geometry + GEOMETRY_SHADER_IDENTIFIER_LENGTH
                                            shader_version_marker_char = trace_line[shader_version_start_offset + 1:shader_version_start_offset + 2]

                                        if shader_version_start_geometry != -1:
                                            shader_version = trace_line[shader_version_start_geometry:shader_version_start_geometry +
                                                                                                      GEOMETRY_SHADER_IDENTIFIER_LENGTH +
                                                                                                      SHADER_VERSION_OFFSET]

                                        # the 'with stream output' call also accepts vertex or domain shaders
                                        elif GEOMETRY_SHADER_WSO_CALL in call:
                                            shader_version_marker_char = ' '
                                            shader_version_start_offset = 0

                                            shader_version_start_vertex = 0

                                            # we need to skip matched combinations which don't fit within the 'vs_x_y' format
                                            while shader_version_marker_char != '_' and shader_version_start_vertex != -1:
                                                shader_version_start_vertex = trace_line.find(VERTEX_SHADER_IDENTIFIER, shader_version_start_offset)
                                                shader_version_start_offset = shader_version_start_vertex + VERTEX_SHADER_IDENTIFIER_LENGTH
                                                shader_version_marker_char = trace_line[shader_version_start_offset + 1:shader_version_start_offset + 2]

                                            if shader_version_start_vertex != -1:
                                                shader_version = trace_line[shader_version_start_vertex:shader_version_start_vertex +
                                                                                                        VERTEX_SHADER_IDENTIFIER_LENGTH +
                                                                                                        SHADER_VERSION_OFFSET]

                                            else:
                                                shader_version_marker_char = ' '
                                                shader_version_start_offset = 0

                                                shader_version_start_domain = 0

                                                # we need to skip matched combinations which don't fit within the 'ds_x_y' format
                                                while shader_version_marker_char != '_' and shader_version_start_domain != -1:
                                                    shader_version_start_domain = trace_line.find(DOMAIN_SHADER_IDENTIFIER, shader_version_start_offset)
                                                    shader_version_start_offset = shader_version_start_domain + DOMAIN_SHADER_IDENTIFIER_LENGTH
                                                    shader_version_marker_char = trace_line[shader_version_start_offset + 1:shader_version_start_offset + 2]

                                                if shader_version_start_domain != -1:
                                                    shader_version = trace_line[shader_version_start_domain:shader_version_start_domain +
                                                                                                            DOMAIN_SHADER_IDENTIFIER_LENGTH +
                                                                                                            SHADER_VERSION_OFFSET]

                                    elif HULL_SHADER_CALL in call:
                                        shader_version_start_hull = 0

                                        # we need to skip matched combinations which don't fit within the 'hs_x_y' format
                                        while shader_version_marker_char != '_' and shader_version_start_hull != -1:
                                            shader_version_start_hull = trace_line.find(HULL_SHADER_IDENTIFIER, shader_version_start_offset)
                                            shader_version_start_offset = shader_version_start_hull + HULL_SHADER_IDENTIFIER_LENGTH
                                            shader_version_marker_char = trace_line[shader_version_start_offset + 1:shader_version_start_offset + 2]

                                        if shader_version_start_hull != -1:
                                            shader_version = trace_line[shader_version_start_hull:shader_version_start_hull +
                                                                                                  HULL_SHADER_IDENTIFIER_LENGTH +
                                                                                                  SHADER_VERSION_OFFSET]

                                    if shader_version is not None:
                                        logger.debug(f'Shader version: {shader_version}')

                                        existing_value = self.stats_dictionaries[STATS_SHADER_VERSIONS].get(shader_version, 0)
                                        self.stats_dictionaries[STATS_SHADER_VERSIONS][shader_version] = existing_value + 1

                            elif API_ENTRY_FORMAT_BASE_CALL in call:
                                if FORMAT_IDENTIFIER in trace_line:
                                    logger.debug(f'Found format on line {trace_line_counter}')

                                    format_start = trace_line.find(FORMAT_IDENTIFIER) + FORMAT_IDENTIFIER_LENGTH
                                    format_value = trace_line[format_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                           format_start)].strip()

                                    # at times the format value can end in a '},' block
                                    format_value = format_value.replace('}', '')

                                    existing_value = self.stats_dictionaries[STATS_FORMATS].get(format_value, 0)
                                    self.stats_dictionaries[STATS_FORMATS][format_value] = existing_value + 1

                                if USAGE_IDENTIFIER in trace_line:
                                    logger.debug(f'Found usage on line {trace_line_counter}')

                                    usage_start = trace_line.find(USAGE_IDENTIFIER) + USAGE_IDENTIFIER_LENGTH
                                    usage_value = trace_line[usage_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                         usage_start)].strip()

                                    # at times there can be a single usage flag, ending in '},'
                                    usage_value = usage_value.replace('}', '')

                                    if not USAGE_SKIP_IDENTIFIER_D3D10_11 in usage_value:
                                        existing_value = self.stats_dictionaries[STATS_USAGE].get(usage_value, 0)
                                        self.stats_dictionaries[STATS_USAGE][usage_value] = existing_value + 1

                                if BIND_FLAGS_IDENTIFIER in trace_line:
                                    logger.debug(f'Found bind flags on line {trace_line_counter}')

                                    if BIND_FLAGS_SKIP_IDENTIFIER not in trace_line:
                                        bind_flags_start = trace_line.find(BIND_FLAGS_IDENTIFIER) + BIND_FLAGS_IDENTIFIER_LENGTH
                                        bind_flags = trace_line[bind_flags_start:trace_line.find(API_ENTRY_VALUE_DELIMITER,
                                                                                                bind_flags_start)].strip()

                                        bind_flags = bind_flags.split(BIND_FLAGS_SPLIT_DELIMITER)

                                        for bind_flag in bind_flags:
                                            bind_flag_stripped = bind_flag.strip()
                                            existing_value = self.stats_dictionaries[STATS_BIND_FLAGS].get(bind_flag_stripped, 0)
                                            self.stats_dictionaries[STATS_BIND_FLAGS][bind_flag_stripped] = existing_value + 1

                    if trace_line_counter > 0 and trace_line_counter % TRACE_LOGGING_CHUNK_CALLS == 0:
                        logger.info(f'Proccessed {trace_line_counter} apitrace lines...')

                self.process_queue.task_done()

            except queue.Empty:
                logger.debug('Processsing thread reset while waiting on empty queue')
                pass

    def join_json(self):
        trace_file_paths = []

        for filename in os.listdir(JSON_EXPORT_FOLDER_NAME):
            if filename.endswith('.json'):
                trace_file_paths.append(os.path.join(JSON_EXPORT_FOLDER_NAME, filename))

        trace_file_paths.sort()

        if len(trace_file_paths) > 0:
            if self.apis_to_skip is not None and not TRACEAPPNAMES_IS_IMPORTED:
                logger.critical('Unable to skip APIs without a traceappnames repository')
                raise SystemExit(7)

            for trace_file_path in trace_file_paths:
                try:
                    logger.info(f'Processing {os.path.basename(trace_file_path)} for joining...')

                    with open(trace_file_path, 'r') as file:
                        file_content = file.read()

                    single_trace_content_items = json.loads(file_content).get(JSON_BASE_KEY)

                    if self.apis_to_skip is not None:
                        binary_name_raw = os.path.basename(trace_file_path).rsplit('.', 1)[0]

                        try:
                            traceappnames_api = TraceAppNames.get(binary_name_raw)[2]
                            if traceappnames_api is not None:
                                logger.info(f'Application API found in traceappnames repository: {traceappnames_api}')
                        except TypeError:
                            traceappnames_api = None

                        if traceappnames_api in self.apis_to_skip:
                            logger.info('Skipped JSON file due to API filter')
                            continue

                    for item in single_trace_content_items:
                        self.json_output[JSON_BASE_KEY].append(item)

                except json.JSONDecodeError:
                    logger.critical(f'Unable to parse JSON file: {trace_file_path}')
                    raise SystemExit(8)

            joined_json_export = json.dumps(self.json_output, sort_keys=True, indent=4,
                                            separators=(',', ': '), ensure_ascii=False)

            with open(self.json_export_path, 'w') as file:
                file.write(joined_json_export)

            logger.info('Joined JSON export complete')

        else:
            logger.info('No JSON export files found')

if __name__ == "__main__":
    # catch SIGTERM and exit gracefully
    signal.signal(signal.SIGTERM, sigterm_handler)
    # catch SIGINT and exit gracefully
    signal.signal(signal.SIGINT, sigint_handler)

    parser = argparse.ArgumentParser(description=('tracestats - generate API call statistics from apitraces'), add_help=False)

    required = parser.add_argument_group('required arguments')
    group = required.add_mutually_exclusive_group(required=True)
    optional = parser.add_argument_group('optional arguments')

    group.add_argument('-i', '--input', help='paths of apitrace files to process', nargs='*', action='append')
    group.add_argument('-j', '--join', help=f'joins all traces in the {JSON_EXPORT_FOLDER_NAME} directory '
                                            f'into a single {JSON_EXPORT_DEFAULT_FILE_NAME} file', action='store_true')

    optional.add_argument('-h', '--help', action='help', help='show this help message and exit')
    optional.add_argument('-o', '--output', help='path and filename of the JSON export')
    optional.add_argument('-n', '--name', help='specify a name for the apitraced application, using double quotes')
    optional.add_argument('-l', '--link', help='specify a web link for the application')
    optional.add_argument('-s', '--skip', help='specify apis to skip, e.g.: d3d9, d3d11')
    optional.add_argument('-d', '--dump', help='dumps the shader binaries included in an apitrace', action='store_true')
    optional.add_argument('-a', '--apitrace', help='path to the apitrace executable')
    optional.add_argument('-w', '--wine', help='use wine to launch the apitrace executable', action='store_true')
    optional.add_argument('-f', '--force', help='force the traceappnames API level if present', action='store_true')

    args = parser.parse_args()

    tracestats = TraceStats(args.input, args.output, args.name, args.link,
                            args.skip, args.dump, args.apitrace, args.wine, args.force)
    if not args.join:
        tracestats.process_traces()
    else:
        tracestats.join_json()

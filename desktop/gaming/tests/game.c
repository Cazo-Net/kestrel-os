/* A small Windows program that draws with Direct3D 11. It stands in for a game in the tests.
 *
 *     game.exe FRAMES           draw this many frames, say how fast that goes, and end
 *     game.exe FRAMES crash     then fail as a game with a bug does
 *     game.exe FRAMES hang      then stop answering, with its window still open
 *     game.exe FRAMES hang full the same, over the whole screen
 */
#define COBJMACROS
#include <d3d11.h>
#include <d3dcompiler.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(call) do { HRESULT r = (call); if (FAILED(r)) { printf("failed: %s: %08lx\n", #call, r); return 1; } } while (0)

static const char SHADERS[] =
    "struct Corner { float4 place : SV_Position; float3 color : COLOR; };\n"
    "Corner corner(uint i : SV_VertexID) {\n"
    "    static const float2 places[3] = { float2(0, 0.8), float2(0.8, -0.8), float2(-0.8, -0.8) };\n"
    "    static const float3 colors[3] = { float3(1, 0, 0), float3(0, 1, 0), float3(0, 0, 1) };\n"
    "    Corner c; c.place = float4(places[i], 0, 1); c.color = colors[i]; return c;\n"
    "}\n"
    "float4 dot(Corner c) : SV_Target { return float4(c.color, 1); }\n";

static double now(void)
{
    LARGE_INTEGER ticks, second;
    QueryPerformanceCounter(&ticks);
    QueryPerformanceFrequency(&second);
    return (double)ticks.QuadPart / second.QuadPart;
}

int main(int argc, char **argv)
{
    int frames = argc > 1 ? atoi(argv[1]) : 60;
    const char *ending = argc > 2 ? argv[2] : "";
    WNDCLASSA kind = { .lpfnWndProc = DefWindowProcA, .hInstance = GetModuleHandleA(NULL), .lpszClassName = "game" };
    RegisterClassA(&kind);
    HWND window = argc > 3
        ? CreateWindowA("game", "Test game", WS_POPUP | WS_VISIBLE, 0, 0, GetSystemMetrics(SM_CXSCREEN),
                        GetSystemMetrics(SM_CYSCREEN), NULL, NULL, kind.hInstance, NULL)
        : CreateWindowA("game", "Test game", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 0, 0, 640, 400, NULL, NULL,
                        kind.hInstance, NULL);

    DXGI_SWAP_CHAIN_DESC wish = {
        .BufferDesc.Format = DXGI_FORMAT_R8G8B8A8_UNORM, .SampleDesc.Count = 1, .BufferCount = 2, .Windowed = TRUE,
        .BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT, .OutputWindow = window, .SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD };
    IDXGISwapChain *chain;
    ID3D11Device *device;
    ID3D11DeviceContext *context;
    D3D_FEATURE_LEVEL level;
    CHECK(D3D11CreateDeviceAndSwapChain(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, 0, NULL, 0, D3D11_SDK_VERSION, &wish, &chain,
                                        &device, &level, &context));
    IDXGIDevice *link;
    IDXGIAdapter *adapter;
    DXGI_ADAPTER_DESC about;
    CHECK(ID3D11Device_QueryInterface(device, &IID_IDXGIDevice, (void **)&link));
    CHECK(IDXGIDevice_GetAdapter(link, &adapter));
    CHECK(IDXGIAdapter_GetDesc(adapter, &about));
    printf("card: %ls, Direct3D %d.%d\n", about.Description, level >> 12, level >> 8 & 15);

    ID3DBlob *code, *error;
    ID3D11VertexShader *corner;
    ID3D11PixelShader *dot;
    CHECK(D3DCompile(SHADERS, strlen(SHADERS), NULL, NULL, NULL, "corner", "vs_5_0", 0, 0, &code, &error));
    CHECK(ID3D11Device_CreateVertexShader(device, ID3D10Blob_GetBufferPointer(code), ID3D10Blob_GetBufferSize(code), NULL, &corner));
    CHECK(D3DCompile(SHADERS, strlen(SHADERS), NULL, NULL, NULL, "dot", "ps_5_0", 0, 0, &code, &error));
    CHECK(ID3D11Device_CreatePixelShader(device, ID3D10Blob_GetBufferPointer(code), ID3D10Blob_GetBufferSize(code), NULL, &dot));

    ID3D11Texture2D *picture;
    ID3D11RenderTargetView *target;
    RECT size;
    CHECK(IDXGISwapChain_GetBuffer(chain, 0, &IID_ID3D11Texture2D, (void **)&picture));
    CHECK(ID3D11Device_CreateRenderTargetView(device, (ID3D11Resource *)picture, NULL, &target));
    GetClientRect(window, &size);
    D3D11_VIEWPORT view = { 0, 0, size.right, size.bottom, 0, 1 };
    const float dark[4] = { 0.06f, 0.08f, 0.12f, 1 };

    double start = now(), told = start;
    for (int i = 0, since = 0; i < frames; i++) {
        MSG message;
        while (PeekMessageA(&message, NULL, 0, 0, PM_REMOVE))
            DispatchMessageA(&message);
        ID3D11DeviceContext_OMSetRenderTargets(context, 1, &target, NULL);
        ID3D11DeviceContext_RSSetViewports(context, 1, &view);
        ID3D11DeviceContext_ClearRenderTargetView(context, target, dark);
        ID3D11DeviceContext_IASetPrimitiveTopology(context, D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
        ID3D11DeviceContext_VSSetShader(context, corner, NULL, 0);
        ID3D11DeviceContext_PSSetShader(context, dot, NULL, 0);
        ID3D11DeviceContext_Draw(context, 3, 0);
        CHECK(IDXGISwapChain_Present(chain, 0, 0));
        since++;
        if (now() - told > 1) {
            printf("%.0f frames a second\n", since / (now() - told));
            fflush(stdout);
            told = now(), since = 0;
        }
    }
    double seconds = now() - start;
    printf("frames: %d in %.2f s, %.1f per second\n", frames, seconds, frames / seconds);
    fflush(stdout);

    if (!strcmp(ending, "crash")) {
        int *volatile nowhere = NULL;
        *nowhere = 1;
    }
    if (!strcmp(ending, "hang"))
        for (;;)
            Sleep(1000);
    return 0;
}

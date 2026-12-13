#pragma once
#include "common.hpp"
#include <d3d11.h>
#include <d3dcompiler.h>
#include <wrl/client.h>

// Optional hardware presentation. The game and the CPU frame cache never depend
// on a working graphics device. Keep both DLLs out of the executable's imports.
class DxPresenter {
    template<class T> using Ptr = Microsoft::WRL::ComPtr<T>;
    using Module = std::unique_ptr<std::remove_pointer_t<HMODULE>,decltype(&FreeLibrary)>;
    Module runtime{LoadLibraryExW(L"d3d11.dll",nullptr,LOAD_LIBRARY_SEARCH_SYSTEM32),FreeLibrary};
    Ptr<ID3D11Device> device;
    Ptr<ID3D11DeviceContext> context;
    Ptr<IDXGISwapChain> swap;
    Ptr<ID3D11RenderTargetView> target;
    Ptr<ID3D11VertexShader> vertex;
    Ptr<ID3D11PixelShader> pixel;
    Ptr<ID3D11SamplerState> point;
    struct Image {
        Ptr<ID3D11Texture2D> texture;
        Ptr<ID3D11ShaderResourceView> view;
    } scene, badge;
    UINT windowWidth=0, windowHeight=0, pitch=0;
    int lastFps=-1;

    bool image(Image &img, UINT w, UINT h) {
        D3D11_TEXTURE2D_DESC desc{};
        desc.Width=w; desc.Height=h; desc.MipLevels=desc.ArraySize=1;
        desc.Format=DXGI_FORMAT_B8G8R8A8_UNORM;
        desc.SampleDesc.Count=1;
        desc.BindFlags=D3D11_BIND_SHADER_RESOURCE;
        return SUCCEEDED(device->CreateTexture2D(&desc,nullptr,&img.texture)) &&
               SUCCEEDED(device->CreateShaderResourceView(img.texture.Get(),nullptr,&img.view));
    }

    bool shaders() {
        Module lib{LoadLibraryExW(L"d3dcompiler_47.dll",nullptr,LOAD_LIBRARY_SEARCH_SYSTEM32),FreeLibrary};
        if (!lib) return false;
        auto compile=reinterpret_cast<pD3DCompile>(GetProcAddress(lib.get(),"D3DCompile"));
        if (!compile) return false;
        static constexpr char shader[]=R"(
            struct V { float4 position : SV_Position; float2 uv : TEXCOORD0; };
            V vs(uint i : SV_VertexID) {
                V v;
                v.uv=float2((i<<1)&2,i&2);
                v.position=float4(v.uv*float2(2,-2)+float2(-1,1),0,1);
                return v;
            }
            Texture2D frame : register(t0);
            SamplerState nearest : register(s0);
            float4 ps(V v) : SV_Target { return float4(frame.Sample(nearest,v.uv).rgb,1); }
        )";
        Ptr<ID3DBlob> vs, ps;
        return SUCCEEDED(compile(shader,sizeof(shader)-1,nullptr,nullptr,nullptr,"vs","vs_4_0",0,0,&vs,nullptr)) &&
               SUCCEEDED(compile(shader,sizeof(shader)-1,nullptr,nullptr,nullptr,"ps","ps_4_0",0,0,&ps,nullptr)) &&
               SUCCEEDED(device->CreateVertexShader(vs->GetBufferPointer(),vs->GetBufferSize(),nullptr,&vertex)) &&
               SUCCEEDED(device->CreatePixelShader(ps->GetBufferPointer(),ps->GetBufferSize(),nullptr,&pixel));
    }

    bool resize(UINT w,UINT h) {
        if (target && windowWidth==w && windowHeight==h) return true;
        context->OMSetRenderTargets(0,nullptr,nullptr);
        target.Reset();
        if (FAILED(swap->ResizeBuffers(0,w,h,DXGI_FORMAT_UNKNOWN,0))) return false;
        Ptr<ID3D11Texture2D> buffer;
        if (FAILED(swap->GetBuffer(0,IID_PPV_ARGS(&buffer))) ||
            FAILED(device->CreateRenderTargetView(buffer.Get(),nullptr,&target))) return false;
        windowWidth=w; windowHeight=h;
        return true;
    }

    void draw(Image &img,int x,int y,int w,int h) {
        D3D11_VIEWPORT viewport{float(x),float(y),float(w),float(h),0.f,1.f};
        context->RSSetViewports(1,&viewport);
        context->PSSetShaderResources(0,1,img.view.GetAddressOf());
        context->Draw(3,0);
        ID3D11ShaderResourceView *none=nullptr;
        context->PSSetShaderResources(0,1,&none);
    }

    bool updateBadge(int fps) {
        if (fps==lastFps) return true;
        if (!badge.texture && !image(badge,86,20)) return false;
        BITMAPINFO info{};
        info.bmiHeader={sizeof(BITMAPINFOHEADER),86,-20,1,32,BI_RGB};
        void *bits=nullptr;
        HDC dc=CreateCompatibleDC(nullptr);
        if (!dc) return false;
        HBITMAP bmp=CreateDIBSection(dc,&info,DIB_RGB_COLORS,&bits,nullptr,0);
        if (!bmp) { DeleteDC(dc); return false; }
        auto old=SelectObject(dc,bmp);
        RECT area{0,0,86,20};
        FillRect(dc,&area,(HBRUSH)GetStockObject(BLACK_BRUSH));
        SetBkMode(dc,TRANSPARENT);
        SetTextColor(dc,RGB(247,184,110));
        SelectObject(dc,GetStockObject(DEFAULT_GUI_FONT));
        auto text=std::to_wstring(fps)+L" FPS ";
        DrawTextW(dc,text.c_str(),-1,&area,DT_RIGHT|DT_VCENTER|DT_SINGLELINE|DT_NOPREFIX);
        GdiFlush();
        context->UpdateSubresource(badge.texture.Get(),0,nullptr,bits,86*4,0);
        SelectObject(dc,old);
        DeleteObject(bmp);
        DeleteDC(dc);
        lastFps=fps;
        return true;
    }
public:
    bool open(HWND hwnd, UINT w, UINT h) {
        if (!runtime) return false;
        auto create=reinterpret_cast<decltype(&D3D11CreateDeviceAndSwapChain)>(
            GetProcAddress(runtime.get(),"D3D11CreateDeviceAndSwapChain"));
        if (!create) return false;
        DXGI_SWAP_CHAIN_DESC desc{};
        desc.BufferDesc.Format=DXGI_FORMAT_B8G8R8A8_UNORM;
        desc.SampleDesc.Count=1;
        desc.BufferUsage=DXGI_USAGE_RENDER_TARGET_OUTPUT;
        desc.BufferCount=2;
        desc.OutputWindow=hwnd;
        desc.Windowed=TRUE;
        desc.SwapEffect=DXGI_SWAP_EFFECT_DISCARD;
        if (FAILED(create(nullptr,D3D_DRIVER_TYPE_HARDWARE,nullptr,D3D11_CREATE_DEVICE_BGRA_SUPPORT,
                          nullptr,0,D3D11_SDK_VERSION,&desc,&swap,&device,nullptr,&context))) return false;
        Ptr<IDXGIFactory> factory;
        if (FAILED(swap->GetParent(IID_PPV_ARGS(&factory))) ||
            FAILED(factory->MakeWindowAssociation(hwnd,DXGI_MWA_NO_ALT_ENTER))) return false;
        Ptr<IDXGIDevice1> queue;
        if (SUCCEEDED(device.As(&queue))) queue->SetMaximumFrameLatency(1);
        D3D11_SAMPLER_DESC sampler{};
        sampler.Filter=D3D11_FILTER_MIN_MAG_MIP_POINT;
        sampler.AddressU=sampler.AddressV=sampler.AddressW=D3D11_TEXTURE_ADDRESS_CLAMP;
        sampler.ComparisonFunc=D3D11_COMPARISON_NEVER;
        sampler.MaxAnisotropy=1;
        pitch=4*w;
        return shaders() && image(scene,w,h) && SUCCEEDED(device->CreateSamplerState(&sampler,&point));
    }

    // PrintWindow on a hidden desktop cannot see DXGI surfaces. Read back only
    // on a print request, never in the normal presentation path.
    bool print(HDC dc, size_t &rightColors) {
        Ptr<ID3D11Texture2D> buffer, staging;
        if (FAILED(swap->GetBuffer(0,IID_PPV_ARGS(&buffer)))) return false;
        D3D11_TEXTURE2D_DESC desc{};
        buffer->GetDesc(&desc);
        desc.Usage=D3D11_USAGE_STAGING;
        desc.BindFlags=desc.MiscFlags=0;
        desc.CPUAccessFlags=D3D11_CPU_ACCESS_READ;
        if (FAILED(device->CreateTexture2D(&desc,nullptr,&staging))) return false;
        context->CopyResource(staging.Get(),buffer.Get());
        D3D11_MAPPED_SUBRESOURCE mapped{};
        if (FAILED(context->Map(staging.Get(),0,D3D11_MAP_READ,0,&mapped))) return false;
        // A cross-process print DC can be inaccessible on isolated desktops.
        // Measure the actual GPU output before attempting to copy it to GDI.
        bool seen[4096]{};
        for (UINT y=windowHeight/10;y<windowHeight-windowHeight/10;++y) {
            auto row=reinterpret_cast<const uint32_t *>(static_cast<const BYTE *>(mapped.pData)+mapped.RowPitch*y);
            for (UINT x=windowWidth-std::min(windowWidth,64u);x<windowWidth;++x) {
                uint32_t rgb=row[x];
                unsigned i=((rgb>>12)&0xf00)|((rgb>>8)&0xf0)|((rgb>>4)&15);
                if (!seen[i]) { seen[i]=true; ++rightColors; }
            }
        }
        BITMAPINFO info{};
        info.bmiHeader={sizeof(BITMAPINFOHEADER),LONG(mapped.RowPitch/4),-LONG(windowHeight),1,32,BI_RGB};
        auto lines=StretchDIBits(dc,0,0,windowWidth,windowHeight,0,0,windowWidth,windowHeight,
                                 mapped.pData,&info,DIB_RGB_COLORS,SRCCOPY);
        context->Unmap(staging.Get(),0);
        return lines>0;
    }

    HRESULT render(const uint32_t *pixels,int clientW,int clientH,int x,int y,int w,int h,int fps) {
        if (!resize(clientW,clientH) || (fps>=0 && !updateBadge(fps))) return E_FAIL;
        context->UpdateSubresource(scene.texture.Get(),0,nullptr,pixels,pitch,0);
        context->OMSetRenderTargets(1,target.GetAddressOf(),nullptr);
        constexpr float black[]={0,0,0,1};
        context->ClearRenderTargetView(target.Get(),black);
        context->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
        context->VSSetShader(vertex.Get(),nullptr,0);
        context->PSSetShader(pixel.Get(),nullptr,0);
        context->PSSetSamplers(0,1,point.GetAddressOf());
        draw(scene,x,y,w,h);
        if (fps>=0) draw(badge,x+w-90,y+4,86,20);
        return S_OK;
    }

    HRESULT present() {
        // Never block the simulation/checkpoint pump behind a full graphics queue.
        return swap->Present(1,DXGI_PRESENT_DO_NOT_WAIT);
    }
};

/* Exercise the actual x86 triangle rasterizer with each track's light table. */
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "raceParticipant.h"
#include "dree_contact.h"
#include "race_frame.h"

int dword_464F14, circuitImageOffsetX_456ABC, circuitImageOffsetY_456AC0;
int drmp_view_width=DRMP_CLASSIC_WIDTH, drmp_view_stride=512, drmp_enhanced_graphics;
int leftMenuInRaceWidth_456AA0, deployedMines_464F60, trxLITTab_4A9EE0[257];
int trxSHA1Bpk_50E718, dword_481BE8, dword_46ECE4, dword_50EF20, dword_50351C;
int dword_4A8A80, dword_4A6AD0, dword_4A7A4C, raceEffectiveHalfWidth_445014, raceEffectiveHalfHeight_44501C;
void *blowiBpk;
Mines raceMines[32];
static int tick;
int refreshScreenWithDelay(void) { return tick; }
void drmp_begin_headlights(void);
void drmp_finish_headlights(void);
void drmp_finish_shadows(void);
extern DrmpPostFx drmp_post_fx[DRMP_FRAME_HEIGHT][DRMP_ULTRA_WIDTH];
extern int trxVARJOTab_466F00[257];
void drmp_draw_mine_explosions(void);
int iluminateTriangle_43D530(int,int,int,int,int,int,int);

static uint8_t screen[512*200], original[sizeof screen], first[sizeof screen], second[sizeof screen];
static void beam(int n, const uint8_t *table)
{
    if (n == 0) iluminateTriangle_43D530(118,119,144,85,109,83,(int)table);
    else iluminateTriangle_43D530(144,123,129,80,104,99,(int)table);
}
static void lights(const uint8_t *table)
{
    for (size_t i=0;i<sizeof original;++i) original[i]=(uint8_t)(i+i/512);
    memcpy(trxLITTab_4A9EE0,table,256);
    memcpy(screen, original,sizeof screen); drmp_begin_headlights();
    beam(0,(uint8_t *)trxLITTab_4A9EE0); memcpy(first,screen,sizeof screen);
    memcpy(screen, original,sizeof screen); drmp_begin_headlights();
    beam(1,(uint8_t *)trxLITTab_4A9EE0); memcpy(second,screen,sizeof screen);
    for (int reverse=0;reverse<=1;++reverse) {
        memcpy(screen,original,sizeof screen);
        drmp_begin_headlights();
        beam(reverse,(uint8_t *)trxLITTab_4A9EE0);
        beam(!reverse,(uint8_t *)trxLITTab_4A9EE0);
        for (size_t i=0;i<sizeof screen;++i)
            assert(screen[i] == (first[i]!=original[i] ? first[i] : second[i]));
    }
}

static void soft_edges(void)
{
    unsigned char *light=(unsigned char *)trxLITTab_4A9EE0;
    unsigned char *shadow=(unsigned char *)trxVARJOTab_466F00;
    static DrmpPostFx recorded[DRMP_FRAME_HEIGHT][DRMP_ULTRA_WIDTH];
    dword_464F14=(int)(intptr_t)screen;
    drmp_enhanced_graphics=1;
    leftMenuInRaceWidth_456AA0=64;
    for(int i=0;i<256;++i) { light[i]=(unsigned char)(i+16); shadow[i]=(unsigned char)(i-7); }
    for(int order=0;order<2;++order) {
        memset(screen,40,sizeof screen);
        drmp_begin_headlights();
        beam(order,light);
        beam(!order,light);
        drmp_finish_headlights();
        for(size_t i=0;i<sizeof screen;++i) assert(screen[i]==40 || screen[i]==56);
        iluminateTriangle_43D530(50,140,170,120,167,77,(int)shadow);
        drmp_finish_shadows();
        if(order==0) memcpy(recorded,drmp_post_fx,sizeof recorded);
        else assert(memcmp(recorded,drmp_post_fx,sizeof recorded)==0);
    }
    int light_edges=0, shadow_edges=0;
    for(int y=0;y<DRMP_FRAME_HEIGHT;++y) {
        for(int x=0;x<drmp_view_width;++x) {
            DrmpPostFx fx=drmp_post_fx[y][x];
            light_edges+=fx.light.coverage!=0;
            shadow_edges+=fx.shadow.coverage!=0;
            if(x<64) {
                assert(!fx.light.coverage && !fx.shadow.coverage);
                assert(screen[512*y+96+x]==40);
            }
        }
    }
    assert(light_edges>0 && shadow_edges>0);
    leftMenuInRaceWidth_456AA0=0;
    drmp_enhanced_graphics=0;
}
static void mines(void)
{
    static uint8_t sprites[6*256];
    blowiBpk=sprites;
    memset(screen,0,sizeof screen);
    for (int frame=0;frame<5;++frame) sprites[256*frame+8*16+8]=(uint8_t)(30+frame);
    deployedMines_464F60=32;
    for (int i=0;i<32;++i) raceMines[i]=(Mines){40+i,20,-1,0};
    raceMines[0]=(Mines){-100,-100,5,10};
    raceMines[1]=(Mines){-100,-100,5,10};
    raceMines[31]=(Mines){64,96,2,13};
    tick=15;
    drmp_draw_mine_explosions();
    assert(deployedMines_464F60==30 && raceMines[0].dword_481C00==42);
    assert(screen[512*96+96+64]==32 && raceMines[29].unk_481C0C==13);
    for (tick=18;tick<=33;++tick) drmp_draw_mine_explosions();
    assert(deployedMines_464F60==29 && screen[512*96+96+64]==34);
}
static void contact(void)
{
    unsigned char masks[2*40*40] = {0};
    RaceParticipantIngame car = {0}, target = {0};
    car.absolutePositionX_4A7DB4 = 88.75f;
    car.absolutePositionY_4A7DB8 = 63.75f;
    target.absolutePositionX_4A7DB4 = 101.5f;
    target.absolutePositionY_4A7DB8 = 70.0f;
    target.participantBpkOffser_4A7D10 = 1600;
    car.dword_4A7DCC = 12.5f;
    car.dword_4A7DD0 = 6.5f;
    masks[1600+820] = 128;
    assert(drmp_spikes_hit(&car,&target,masks));
    target.hasFinishedTheRace_4A7E0C = 1;
    assert(!drmp_spikes_hit(&car,&target,masks));
    target.hasFinishedTheRace_4A7E0C = 0;
    target.participantBpkOffser_4A7D10 = 0;
    assert(!drmp_spikes_hit(&car,&target,masks));
    Mines mine = {89,64,-1,0};
    masks[820-41] = 4;
    assert(drmp_mine_hit(&car,&mine,masks));
    mine.unk_481C08 = 0;
    assert(!drmp_mine_hit(&car,&mine,masks));
}
static void turning_lights(void)
{
    /* A turned beam must stay inside its three projected vertices. */
    static const int offsets[4]={162,170,190,198}, radii[4]={36,40,40,36};
    unsigned char *lut=(unsigned char *)trxLITTab_4A9EE0;
    memset(lut, 3, 256);
    int worst=0, badAngle=0;
    for (int angle=0;angle<360;++angle) {
        int x[4],y[4];
        for (int i=0;i<4;++i) {
            double r=(angle+offsets[i])*0.01745329251994444;
            x[i]=150+(int)(sin(r)*radii[i]);
            y[i]=100+(int)(cos(r)*radii[i]*0.833333);
        }
        for (int i=0;i<3;++i) {
            drmp_begin_headlights();
            memset(screen,0,sizeof screen);
            iluminateTriangle_43D530(150,100,x[i],y[i],x[i+1],y[i+1],(int)lut);
            int covered=0;
            int left=(int)fmin(150,fmin(x[i],x[i+1])),right=(int)fmax(150,fmax(x[i],x[i+1]));
            int top=(int)fmin(100,fmin(y[i],y[i+1])),bottom=(int)fmax(100,fmax(y[i],y[i+1]));
            for (int yy=0; yy<200; ++yy)
                for(int xx=0;xx<320;++xx)
                    if (screen[512*yy+96+xx]) {
                        ++covered;
                        if (!(xx<left || xx>right || yy<top || yy>bottom)) continue;
                        int outside=(int)fmax(fmax(left-xx,xx-right),fmax(top-yy,yy-bottom));
                        if (outside>worst) { worst=outside; badAngle=angle; }
                    }
            assert(covered>0);
        }
    }
    if (worst) fprintf(stderr,"Beam exceeds bounds by %d pixels at heading %d\n",worst,badAngle);
    assert(!worst);
}
int main(int argc,char **argv)
{
    uint8_t table[256];
    assert(argc==2);
    FILE *in=fopen(argv[1],"rb");
    assert(in);
    dword_464F14=(int)screen;
    for(int track=1;track<=9;++track) {
        assert(fread(table,1,sizeof table,in)==sizeof table);
        lights(table);
    }
    fclose(in);
    soft_edges();
    mines();
    contact();
    turning_lights();
    puts("PASS: 360 headings, overlapping beams on 9 tracks, soft edges, mine animation and sprite-mask collisions.");
}


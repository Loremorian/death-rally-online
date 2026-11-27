#pragma once

// Original illustrations for the four market cards. Draw in a 100-unit square.
inline void drawMarketIcon(HDC dc, int x, int y, int size, int supply) {
    auto px = [&](int v) { return x + MulDiv(v,size,100); };
    auto py = [&](int v) { return y + MulDiv(v,size,100); };
    auto shape = [&](COLORREF color, std::initializer_list<POINT> points) {
        std::vector<POINT> scaled;
        for(auto p : points) scaled.push_back({px(p.x),py(p.y)});
        auto brush=CreateSolidBrush(color);
        auto oldBrush=SelectObject(dc,brush);
        auto oldPen=SelectObject(dc,GetStockObject(NULL_PEN));
        Polygon(dc,scaled.data(),int(scaled.size()));
        SelectObject(dc,oldPen);
        SelectObject(dc,oldBrush);
        DeleteObject(brush);
    };
    auto oval = [&](int l,int t,int r,int b,COLORREF color) {
        auto brush=CreateSolidBrush(color);
        auto oldBrush=SelectObject(dc,brush);
        auto oldPen=SelectObject(dc,GetStockObject(NULL_PEN));
        Ellipse(dc,px(l),py(t),px(r),py(b));
        SelectObject(dc,oldPen);
        SelectObject(dc,oldBrush);
        DeleteObject(brush);
    };
    const COLORREF steel=RGB(133,154,162), light=RGB(227,226,209), dark=RGB(56,74,81);
    const COLORREF gold=RGB(244,181,74), red=RGB(181,61,47);
    if(supply==0) {
        oval(7,39,93,80,dark);
        oval(7,28,93,68,steel);
        oval(19,38,81,60,dark);
        oval(32,25,68,54,light);
        oval(39,30,61,46,red);
        oval(45,32,54,39,gold);
    } else if(supply==1) {
        shape(dark,{{7,52},{93,52},{93,75},{7,75}});
        shape(steel,{{7,46},{93,46},{93,62},{7,62}});
        for(int offset : {0,26,52}) {
            shape(light,{{14+offset,54},{25+offset,22},{36+offset,54}});
            shape(dark,{{25+offset,22},{36+offset,54},{25+offset,54}});
        }
    } else if(supply==2) {
        shape(dark,{{35,14},{67,14},{77,29},{77,81},{64,92},{33,92},{23,81},{23,29}});
        shape(red,{{31,29},{69,29},{69,77},{61,85},{39,85},{31,77}});
        shape(steel,{{37,13},{63,13},{63,24},{37,24}});
        shape(gold,{{53,33},{41,58},{51,58},{46,77},{63,49},{52,49}});
    } else {
        shape(dark,{{16,66},{56,26},{56,15},{68,8},{78,12},{68,24},{75,32},{88,22},{90,33},{82,45},{69,47},{31,84},{20,86}});
        shape(steel,{{15,60},{54,22},{54,12},{66,5},{76,9},{66,21},{73,29},{86,19},{88,30},{80,42},{66,43},{29,80},{18,82}});
        oval(19,65,32,78,dark);
        shape(gold,{{47,49},{88,49},{88,56},{74,56},{85,68},{80,73},{67,61},{67,86},{60,86},{60,60},{48,73},{43,68},{55,56},{47,56}});
    }
}

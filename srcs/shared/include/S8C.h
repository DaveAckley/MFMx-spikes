#pragma once  /* -*- C++ -*- */
// SPDX-License-Identifier: GPL-3.0-or-later

#include "itype.h"
#include <string>
#include "MDist.h"

namespace MFM {
  template <class UCTYPE> struct UxC; // forward
  using U8C = UxC<u8>;

  template <class TYPE> struct Point; // forward
  using SPoint = Point<s32>; 
  
  struct S8C {
    S8C() : x(0) , y(0) { }
    S8C(s32 sx, s32 sy) : x(sx), y(sy) { }
    S8C(const SPoint sp) ;
    S8C(const U8C u) ;

    s8 x, y;

    S8C operator+(const S8C other) const { return S8C(x+other.x,y+other.y); }
    S8C operator-(const S8C other) const { return S8C(x-other.x,y-other.y); }

    bool operator==(const S8C & other) const { return x==other.x && y==other.y; }
    bool operator!=(const S8C & other) const { return !(*this == other); }
    S8C operator*(const S8C & other) const { return S8C(x * other.x, y * other.y); }
    S8C operator/(const S8C & other) const { return S8C(x / other.x, y / other.y); }
    S8C operator%(const S8C & other) const { return S8C(x % other.x, y % other.y); }

    S8C operator*(const s32 scalar) const { return S8C(x * scalar, y * scalar); }
    S8C operator/(const s32 scalar) const { return S8C(x / scalar, y / scalar); }
    S8C operator%(const s32 scalar) const { return S8C(x % scalar, y % scalar); }
    
    static bool onBoardCT6Coord(S8C c) ;

    bool toU8C(U8C& u) const ;        //< return false if x or y < 0
    U8C toU8COrDie() const ;
    U8C abs() const ;           //< component-wise

    u16 length() const {
      u16 l = 0;
      l += (x<0) ? -x: x;
      l += (y<0) ? -y: y;
      return l;
    }

    std::string to_string() const {
      return
        std::string("S8C(") + std::to_string(x) +
        "," + std::to_string(y) + ")";
    }

    std::string to_repr() const {
      return
        std::string("<S8:x=") + std::to_string(x) +
        ",y=" + std::to_string(y) + ">";
    }

    static S8C makeS8CFromDir8(Dir8 d8) {
      switch (d8) {
      case D8_NT: return S8C( 0,-1);
      case D8_NW: return S8C(-1,-1);
      case D8_WT: return S8C(-1, 0);
      case D8_SW: return S8C(-1, 1);
      case D8_ST: return S8C( 0, 1);
      case D8_SE: return S8C( 1, 1);
      case D8_ET: return S8C( 1, 0);
      case D8_NE: return S8C( 1,-1);
      default: FAIL(ILLEGAL_ARGUMENT);
      }
    }

    static S8C makeS8CFromDir4(Dir4 d4) {
      switch (d4) {
      case D4_N: return S8C( 0,-1);
      case D4_W: return S8C(-1, 0);
      case D4_S: return S8C( 0, 1);
      case D4_E: return S8C( 1, 0);
      default: FAIL(ILLEGAL_ARGUMENT);
      }
    }

  };

  struct S8CRange {
    S8C start, end;

    u32 area() const {
      return
        (end.x - start.x +1) *
        (end.y - start.y +1);
    }
  };
}

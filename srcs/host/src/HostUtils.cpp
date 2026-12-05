// SPDX-License-Identifier: GPL-3.0-or-later
#include "HostUtils.h"
#include <time.h>
#include <cstring>
#include <stdio.h>
#include <stdarg.h>
#include <stdlib.h>
#include <ctype.h>              // for isprint
#include <filesystem>
#include <cxxabi.h>             // for demangle ugh
#include "BHLog.h"
#include <string>
#include <regex>
#include "utils.h" // for XSTR_MACRO
#include "FileIDs.h" // for GET_FILE_ID

// for execShellCmd
#include <array>
#include <cstdio>
#include <memory>
#include <stdexcept>
#include <string>


namespace MFM {

  u8 p1(void *p) { return *(u8*)p; }
  u16 p2(void *p) { return *(u16*)p; }
  u32 p4(void *p) { return *(u32*)p; }
  u64 p8(void *p) { return *(u64*)p; }

  int strcmp_s(const char * s1, const char * s2) {
    return ::strcmp(s1,s2);
  }

  void sleepUsec(u32 usec) {
    struct timespec ts;
    const u32 ONE_THOUSAND = 1'000u;
    const u32 ONE_MILLION = ONE_THOUSAND * ONE_THOUSAND;
    ts.tv_sec = usec/ONE_MILLION;
    ts.tv_nsec = (usec%ONE_MILLION)*ONE_THOUSAND;
    nanosleep(&ts,NULL);
  }

  static std::chrono::time_point<std::chrono::system_clock> startTime;
  static std::chrono::time_point<std::chrono::steady_clock> steadyStartTime;
  void initHostClocks() {
    startTime = std::chrono::system_clock::now();
    steadyStartTime = std::chrono::steady_clock::now();
  }

  double secondsSinceStart(TimeStamp tothis) {
    typedef std::chrono::duration<double> dsecs;
    dsecs secs = dsecs(tothis - steadyStartTime);
    double seconds = secs.count();
    return seconds;
  }

  double runTimeSeconds() {
    TimeStamp now = std::chrono::steady_clock::now();
    return secondsSinceStart(now);
  }

  std::string dateTimeStamp() {
    char buf[100];
    std::time_t time = std::time({});
    std::strftime(buf,100, "%Y%m%d-%H%M%S", std::localtime(&time));
    return std::string(buf);
  }

  u32 millisElapsed() {
    auto now = std::chrono::system_clock::now();
    u32 millis = (now - startTime) / std::chrono::milliseconds(1);
    return millis;
  }

  static std::string hostlogdir;
  static FILE * hostlogfile = NULL;

  FILE * getHostLog() {
    MFM_API_ASSERT_NONNULL(hostlogfile);
    return hostlogfile;
  }

  std::string getSimDir() {
    MFM_API_ASSERT_NONNULL(hostlogfile);
    return hostlogdir;
  }

  std::string getDumpPathForKey(const BHTag & key) {
    return getSimDir() + "dumps/" + key.to_string() + ".core";
  }

  void initHostLogging() {
    std::string dt = dateTimeStamp();
#ifndef PROJECT_SOURCE_DIR
#error "Need PROJECT_SOURCE_DIR"
#endif    
    std::string path = XSTR_MACRO(PROJECT_SOURCE_DIR);
    std::regex pat("/spikes/([^/]+)/");
    std::smatch matches;
    std::string spike = "";
    if (std::regex_search(path, matches, pat)) {
      spike = matches[1].str() + "-";
    }
    
    // $MFMX_RUN_BASE picks the parent dir of the run dir (e.g. a disk
    // dir that survives a reboot, for a run that may need one); unset
    // or empty: /tmp as always, so the space comes back at boot.
    std::string base = "/tmp/";
    const char * envbase = getenv("MFMX_RUN_BASE");
    if (envbase && envbase[0]) {
      base = envbase;
      if (base.back() != '/') base += '/';
    }
    hostlogdir = base + std::string(spike) + "MFMX-" + dt + "/";
    // create dirs to hold all the rest.
    std::filesystem::create_directories(hostlogdir+"tiles/"); // for T6TADR BHTags
    std::filesystem::create_directories(hostlogdir+"host/");  // for hc000 BHTags
    std::filesystem::create_directories(hostlogdir+"dumps/"); // for T6 core dumps
    std::filesystem::create_directories(hostlogdir+"misc/");  // for all other BHTags
    std::string logpath = hostlogdir + "all.mfmk";            // MFMxLogJumpr extension
    hostlogfile = fopen(logpath.c_str(),"w+"); // just stomp on existing come on
    fprintf(hostlogfile,"pid=%d,tid=%lu\n",
            ::getpid(),
            std::hash<std::thread::id>{}(std::this_thread::get_id()));
  }

  static std::string getSimDirForKey(const BHTag & key) {
    std::string keypath = hostlogdir;
    const char * ext = ".mfmk"; // assume structured mark logging
    if (key.mType == TagType::T6TADR) 
      keypath.append("/tiles/");
    else if (key.mType == TagType::HOSTCT)
      keypath.append("/host/");
    else {
      keypath.append("/misc/");
      ext = ".txt";             // or assume random unformatted text
    }
    keypath.append(key.to_string());
    keypath.append(ext);
    return keypath;
  }

  std::ofstream getOStreamLogForKey(const BHTag & key) { // CALLER MUST CLOSE RETURNED ofstream
    std::string keypath = getSimDirForKey(key);
      
    std::ofstream ofs(keypath, std::ios::app);
    ofs << "---" << runTimeSeconds() << "---" << std::endl;
    return ofs;
  }

  FILE * getHostLogForKey(const BHTag & key) { // CALLER MUST CLOSE RETURNED FILE *
    std::string keypath = getSimDirForKey(key);
      
    FILE * keylog = fopen(keypath.c_str(),"a"); // make then append
    static auto last = runTimeSeconds();
    auto now = runTimeSeconds();
    if (now >= last + 1) {
      fprintf(keylog,"---%0.4f---\n",now);
      last = now;
    }
    return keylog;
  }

  void EEvprintf(const char * file, u32 line, const char * fmt, va_list args) {
    FILE * logfile = getHostLog();
    char * base = strrchr((char*) file,'/');
    if (base) file = base+1;
    fprintf(logfile,"%s:%d: ",file,line);
    BHLog & bhl = BHLog::getTheBHLog();
    bhl.logLockStates();
    vfprintf(logfile,fmt,args);
    fflush(logfile);
  }

  void KTEEwrite(const BHTag & key, const u8 * bytes, u32 len) {
    FILE * logfile = getHostLogForKey(key);
    fwrite((const char *) bytes,len,1u,logfile);
    fclose(logfile);
  }

  u32 searchForFileId(const char * path) { // keep stripping dirs until found or none
    const char * suf;
    u32 ret;
    for (suf = path; (*suf != 0) && ((ret = GET_FILE_ID(suf))==0); ) {
      while (*suf) if (*++suf == '/') break;
    }
    return ret;
  }

  void KTEEprintf(const BHTag & key, const char * file, u32 line, const char * fmt, ...) {
    u32 fid = searchForFileId(file);
    u32 tid = gettid();
    std::string mark = makeMark(fid, line, 5, U8C(tid&0xff,(tid>>8)&0xff), "ht", "->");
    // TIMESTAMP?
    //    char * base = strrchr((char*) file,'/');
    //    if (base) file = base+1;

    va_list args;
    va_start(args, fmt);
    FILE * logfile = getHostLogForKey(key);
    fprintf(logfile,"%s ",mark.c_str());
    vfprintf(logfile,fmt,args);
    va_end(args);
    fclose(logfile);
  }

  void EEprintf(const char * file, u32 line, const char * fmt, ...) {
    FILE * logfile = getHostLog();
    char * base = strrchr((char*) file,'/');
    if (base) file = base+1;
    fprintf(logfile,"%s:%d: ",file,line);
    //BHLog & bhl = BHLog::getTheBHLog();
    //bhl.logLockStates();
    va_list args;
    va_start(args, fmt);
    vfprintf(logfile,fmt,args);
    va_end(args);
    fflush(logfile);
  }

  void interpretFailBits(u8 failbits, u8 * data, u32 count) {
    const char chars[] = "BTT0T1T2NC";
    u32 next = 0u;
    for (u32 h = 0u; h<5u; ++h) {
      if (failbits & (1<<h)) {
        if (next < count-1) data[next++] = chars[2*h];
        if (next < count-1) data[next++] = chars[2*h+1];
      }
    }
    if (next == 0u && next < count-1)
      data[next++] = '+'; // all good
    if (next < count)
      data[next] = 0u;
  }
  
  std::string pct4(u64 num, u64 den) {
    if (den == 0u) return "---%";
    constexpr u64 oneC= 100u;
    constexpr u64 tenK = oneC*oneC;
    u64 tKrat = tenK * num / den;
    // [0 .. )

    if (tKrat >= 10'000u*oneC) return "+++%";

    if (tKrat >= 100u*oneC)
      return std::to_string(tKrat/oneC) + "%"; // '999%'

    // else [0 .. 10,000)
    if (tKrat >= 10u*oneC)
      return std::string(" ")
        + std::to_string(tKrat/oneC) + "%"; // ' 99%'

    // else [0 .. 1,000)      
    if (tKrat >= 1u*oneC) 
      return std::to_string(tKrat/oneC) + "."
        + std::to_string(tKrat/oneC%10u) + "%";

    // else [0 .. 100)
    if (tKrat > 10u)
      return std::string(".")
        + std::to_string((tKrat/10u) % 10u)
        + std::to_string(tKrat % 10u) + "%";

    // else [0 .. 10)
    return "0%";   
  }

  std::string toHex(u64 num) {
    std::string s(2*sizeof(u64),'.');
    const auto res = std::to_chars(s.data(), s.data() + s.size(), num, 16);
    return s.substr(0,res.ptr - s.data());
  }

  std::string size4(u64 num) {
    std::string ret;
    const u32 scaler = 1000;
    const char suffixes[] = ".KMGTQ";
    if (num < 10*scaler) {
      u32 n = scaler;
      while (n > 1u && num < n) {
        ret += " ";
        n /= 10u;
      }
      ret += std::to_string(num);        
      return ret;
    }
    for (u32 i = 0; i < sizeof(suffixes); ++i) {
      if (num < scaler) {
        if (num < scaler/100u) ret += " ";
        if (num < scaler/10u) ret += " ";
        ret += std::to_string(num) + suffixes[i];
        break;
      }
      if (num < 10*scaler && i < sizeof(suffixes) - 1) {
        u32 unum = (u32) num;
        u32 intpart = unum / scaler;
        u32 fracpart = (unum - intpart * scaler) / 100;
        ret += std::to_string(intpart);
        ret += ".";
        ret += std::to_string(fracpart);
        ret += suffixes[i + 1];
        break;
      }
      num /= scaler;
    }
    return ret;
  }

  std::string demangleCpp(const char* typeName) {
    int status = 1;
    std::unique_ptr<char, void(*)(void*)> res {
      abi::__cxa_demangle(typeName, NULL, NULL, &status),
      std::free
    };
    return (status==0) ? res.get() : typeName ;
  }
  
  // Run `cmd` through the shell and return its stdout as a std::string.
  // Throws std::runtime_error if popen fails. Stderr is NOT captured.
  std::string execShellCmd(const std::string& cmd) {
    // RAII wrapper: pclose is called automatically on scope exit / throw.
    std::unique_ptr<FILE, int(*)(FILE*)> pipe(popen(cmd.c_str(), "r"), pclose);
    if (!pipe) {
      throw std::runtime_error("popen() failed for: " + cmd);
    }

    std::array<char, 4096> buf;     // larger buffer = fewer reads
    std::string result;
    while (std::fgets(buf.data(), buf.size(), pipe.get()) != nullptr) {
      result.append(buf.data());
    }
    return result;
  }

  std::string makeMark(u32 fid, u32 lid, u32 dev, U8C noc0, std::string hartname, std::string msg) {
    return makeMark(std::to_string(fid)+":"+std::to_string(lid), dev, noc0, hartname, msg);
  }

  std::string makeMark(std::string fidl, u32 dev, U8C noc0, std::string hartname, std::string msg) {
    return std::string("{")
      + fidl
      + " " + std::to_string(1) // time NYI
      + " " + std::to_string(dev) // bh#
      + " " + std::to_string(noc0.x)
      + "," + std::to_string(noc0.y)
      + " " + hartname
      + " " + msg
      + "}";
  }

  std::string tryASCIIParse(u32 le) {
    std::string ret="";
    for (u32 i = 0; i < 4; ++i) {
      u8 byte = le&0xff;
      le >>= 8;
      if (isprint(byte)) ret += byte;
      else if (byte=='\n') ret += "\\n";
      else ret += '.';
    }
    return std::string("'")+ret+"'";
  }

  u32 countDecimalDigits(u32 num) {
    u32 count = 0;
    while (num > 0) {
      ++count;
      num /= 10;
    }
    return count;
  }

  void initHostUtils() {
    static bool initted = false;
    MFM_API_ASSERT_STATE(!initted); // rumemba: one ping only.
    initHostClocks();
    initHostLogging();
    initted = true;
  }

}

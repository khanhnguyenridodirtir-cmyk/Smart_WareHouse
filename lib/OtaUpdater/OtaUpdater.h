#pragma once
#include <Arduino.h>
#include "GatewayLink.h"

class OtaUpdater {
private:
  static constexpr uint32_t RESTART_DELAY_MS = 300;

  GatewayLink &gateway_;
  bool     inProgress_     = false;
  bool     restartPending_ = false;
  uint16_t totalChunks_    = 0;
  uint16_t expectedIndex_  = 0;
  uint32_t restartStartMs_ = 0;

  void handleBegin(Protocol::OtaBeginPacket &pkt);
  void handleChunk(Protocol::OtaChunkPacket &pkt);
  void handleEnd(Protocol::OtaEndPacket &pkt);
  void abortWithError(const char *cmdId, const char *reason);

public:
  explicit OtaUpdater(GatewayLink &gateway) : gateway_(gateway) {}
  void poll();
  bool isBusy() const { return inProgress_ || restartPending_; }
};
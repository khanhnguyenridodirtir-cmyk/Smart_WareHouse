#include "OtaUpdater.h"
#include <Update.h>
#include <cstdio>
#include <cstring>

namespace {
template <size_t N>
inline void terminateStr(char (&buf)[N]) {
  buf[N - 1] = '\0';
}
}  // namespace

void OtaUpdater::poll() {
  if (restartPending_) {
    if (millis() - restartStartMs_ >= RESTART_DELAY_MS) {
      ESP.restart();
    }
    return;
  }

  Protocol::OtaBeginPacket beginPkt{};
  if (gateway_.popOtaBegin(beginPkt)) handleBegin(beginPkt);

  Protocol::OtaChunkPacket chunkPkt{};
  if (gateway_.popOtaChunk(chunkPkt)) handleChunk(chunkPkt);

  Protocol::OtaEndPacket endPkt{};
  if (gateway_.popOtaEnd(endPkt)) handleEnd(endPkt);
}

void OtaUpdater::abortWithError(const char *cmdId, const char *reason) {
  inProgress_ = false;
  Update.abort();
  gateway_.sendAck(cmdId, "failed", reason);
}

void OtaUpdater::handleBegin(Protocol::OtaBeginPacket &pkt) {
  if (inProgress_) {
    Update.abort();
    inProgress_ = false;
  }

  terminateStr(pkt.commandId);
  terminateStr(pkt.firmwareVer);
  terminateStr(pkt.md5);

  Serial.printf("[OTA] Nhan ota.begin: ver=%s | size=%lu bytes | chunks=%u | md5=%s\n",
                pkt.firmwareVer, static_cast<unsigned long>(pkt.totalSize),
                pkt.totalChunks, pkt.md5);

  totalChunks_   = pkt.totalChunks;
  expectedIndex_ = 0;

  if (std::strlen(pkt.md5) == 32) {
    Update.setMD5(pkt.md5);
  }

  if (pkt.totalSize > 0 && Update.begin(pkt.totalSize)) {
    inProgress_ = true;
    Serial.println("[OTA] Update.begin OK -> Gui acknowledged");
    gateway_.sendAck(pkt.commandId, "acknowledged", "ota_begin_ok");
  } else {
    const char *errStr = (pkt.totalSize == 0) ? "size_is_zero" : Update.errorString();
    Serial.printf("[OTA] Update.begin THAT BAI: %s\n", errStr);
    gateway_.sendAck(pkt.commandId, "failed", errStr);
  }
}

void OtaUpdater::handleChunk(Protocol::OtaChunkPacket &pkt) {
  terminateStr(pkt.commandId);

  if (!inProgress_) {
    gateway_.sendAck(pkt.commandId, "failed", "ota_not_started");
    return;
  }

  if (pkt.dataLen == 0 || pkt.dataLen > Protocol::OTA_MAX_CHUNK) {
    abortWithError(pkt.commandId, "invalid_chunk_len");
    return;
  }

  if (pkt.index != expectedIndex_) {
    gateway_.sendAck(pkt.commandId, "failed", "out_of_order");
    return;
  }

  char ackMsg[32];
  if (Update.write(pkt.data, pkt.dataLen) != pkt.dataLen) {
    std::snprintf(ackMsg, sizeof(ackMsg), "chunk_%u_write_fail", pkt.index);
    abortWithError(pkt.commandId, ackMsg);
    return;
  }

  expectedIndex_++;
  std::snprintf(ackMsg, sizeof(ackMsg), "chunk_%u_ok", pkt.index);
  gateway_.sendAck(pkt.commandId, "acknowledged", ackMsg);
}

void OtaUpdater::handleEnd(Protocol::OtaEndPacket &pkt) {
  terminateStr(pkt.commandId);

  if (!inProgress_) {
    gateway_.sendAck(pkt.commandId, "failed", "ota_not_started");
    return;
  }

  if (totalChunks_ > 0 && expectedIndex_ != totalChunks_) {
    abortWithError(pkt.commandId, "incomplete_chunks");
    return;
  }

  inProgress_ = false;
  if (Update.end(true)) {
    Serial.println("[OTA] Hoan tat 100%! Chuan bi khoi dong lai...");
    gateway_.sendAck(pkt.commandId, "acknowledged", "ota_end_ok");
    restartPending_ = true;
    restartStartMs_ = millis();
  } else {
    Serial.printf("[OTA] Update.end THAT BAI: %s\n", Update.errorString());
    gateway_.sendAck(pkt.commandId, "failed", "ota_md5_or_end_failed");
  }
}
/*
  Błażej Pawluk

  Praca inżynierska: "Samojezdna platforma do skanowania pomieszczeń"
  Implementacja komunikacji wychodzącej (opis i protokół w comm_out.h)
*/

#include <Arduino.h>
#include "comm_out.h"
#include "encoders.h"
#include "sonar.h"
#include "mpu.h"
#include "position.h"
#include "radar.h"

// wiadomość jest wysyłana dopiero, gdy bufor nadawczy (64 B, wolne max 63 B) jest całkowicie pusty;
const uint8_t TX_FREE_MIN = SERIAL_TX_BUFFER_SIZE - 1;

const unsigned long CONNECTION_INTERVAL_MS = 100;
static unsigned long lastConnectionMs = 0;

// cykl wysyłania: jedna wiadomość w kolejności ENC, DIST, MPU, POS
enum SendPhase : uint8_t {SEND_IDLE, SEND_ENC, SEND_DIST, SEND_MPU, SEND_POS};
static SendPhase sendPhase = SEND_IDLE;

// wynik pomiaru sonaru czekający na wysłanie
static bool distPending = false;
static int distAngle = 0;
static unsigned int distMm = 0;
static Pose distPose = {0, 0, 0};

// wypisuje pozę w formacie <x>,<y>,<theta>
static void printPose(const Pose& pose) {
  Serial.print(lround(pose.x));
  Serial.print(',');
  Serial.print(lround(pose.y));
  Serial.print(',');
  Serial.print(lround(pose.heading * 100));
}

// wypisuje dane z enkoderów w formacie: A:ENC:<left>,<right>\n
static void sendEnc() {
  unsigned long left, right;
  encodersRead(left, right);

  Serial.print(F("A:ENC:"));
  Serial.print(left);
  Serial.print(',');
  Serial.println(right);
}

// wypisuje wynik pomiaru sonaru w formacie: A:DIST:<angle>,<distance>,<x>,<y>,<theta>\n
static void sendDist(int angle, unsigned int mm, const Pose& pose) {
  Serial.print(F("A:DIST:"));
  Serial.print(angle);
  Serial.print(',');
  Serial.print(mm);
  Serial.print(',');
  printPose(pose);
  Serial.println();
}

// wypisuje dane z MPU6050 w formacie: A:MPU:<ax>,<ay>,<az>,<gx>,<gy>,<gz>,<temp>\n
static void sendMPU() {
  MpuData data;
  if (!mpuRead(data)) return;

  Serial.print(F("A:MPU:"));
  Serial.print(data.ax);
  Serial.print(',');
  Serial.print(data.ay);
  Serial.print(',');
  Serial.print(data.az);
  Serial.print(',');
  Serial.print(data.gx);
  Serial.print(',');
  Serial.print(data.gy);
  Serial.print(',');
  Serial.print(data.gz);
  Serial.print(',');
  Serial.println(data.temp);
}

// wypisuje dane o pozycji w formacie: A:POS:<x>,<y>,<angle>,<velocity>\n
static void sendPos() {
  Serial.print(F("A:POS:"));
  printPose(positionGet());
  Serial.print(',');
  Serial.println(lround(velocity));
}

void commQueueDist(int angle, unsigned int mm, const Pose& pose) {
  distAngle = angle;
  distMm = mm;
  distPose = pose;
  distPending = true;
}

void commStartSendCycle() {
  if (sendPhase != SEND_IDLE) return;
  if (!radarOn) sonarStart(); // wynik trafi do commQueueDist() i zostanie wysłany w fazie DIST
  sendPhase = SEND_ENC;
}

void commResetSendCycle() {
  sendPhase = SEND_IDLE;
  distPending = false;
}

void commSendNext() {
  if (Serial.availableForWrite() < TX_FREE_MIN) return;

  // pomiar radaru jest wysyłany od razu; pomiar z cyklu dopiero w fazie DIST (po ENC)
  if (distPending && (radarOn || sendPhase == SEND_IDLE || sendPhase == SEND_DIST)) {
    distPending = false;
    sendDist(distAngle, distMm, distPose);
    if (sendPhase == SEND_DIST) sendPhase = SEND_MPU;
    return;
  }

  switch (sendPhase) {
    case SEND_ENC:
      sendEnc();
      sendPhase = SEND_DIST;
      break;
    case SEND_DIST:
      // czekamy na wynik pomiaru z cyklu; w trybie radaru DIST wysyła radar, więc pomijamy
      if (radarOn || !sonarIsBusy()) sendPhase = SEND_MPU;
      break;
    case SEND_MPU:
      sendMPU();
      sendPhase = SEND_POS;
      break;
    case SEND_POS:
      sendPos();
      sendPhase = SEND_IDLE;
      break;
    case SEND_IDLE:
      break;
  }
}

void commRequestConnection() {
  if (millis() - lastConnectionMs < CONNECTION_INTERVAL_MS) return;
  if (Serial.availableForWrite() < TX_FREE_MIN) return;
  Serial.println(F("A:CONNECTION"));
  lastConnectionMs = millis();
}
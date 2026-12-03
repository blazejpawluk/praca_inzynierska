/*
  Błażej Pawluk

  Praca inżynierska: "Samojezdna platforma do skanowania pomieszczeń"
  Biblioteka obsługująca sterowanie sonarem ultradźwiękowym HC-SR04

  Połączenie: TRIG=A3, ECHO=A2

  Pomiar nie blokuje programu: sonarStart() wyzwala pomiar, czas trwania echa mierzy
  przerwanie PCINT1 (interrupts.cpp), a sonarPoll() zwraca wynik, gdy jest gotowy
*/

#pragma once

#include <Arduino.h>
#include "position.h"

// bit pinu ECHO w rejestrze PINC
const uint8_t ECHO_BIT = 0b100; // PC2 = A2

void sonarInit();

// rozpoczyna pomiar
void sonarStart();

// zwraca true, gdy pomiar się zakończył
// mm - odległość (0 = brak echa lub poza zakresem), angle i pose - kąt serwa i poza pojazdu w chwili wyzwolenia pomiaru
bool sonarPoll(unsigned int& mm, int& angle, Pose& pose);

bool sonarIsBusy();

// porzuca trwający pomiar
void sonarCancel();

// wywoływane z przerwania PCINT1; state - stan pinów, changed - piny, które zmieniły stan
void sonarISR(uint8_t state, uint8_t changed, unsigned long now);
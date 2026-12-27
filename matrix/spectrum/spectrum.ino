// UNO Q: Linux measures the signal. The STM32 only receives 13 bar heights.
#include <Arduino_LED_Matrix.h>
#include <Arduino_RouterBridge.h>

Arduino_LED_Matrix matrix;
static uint8_t pixels[8 * 13];
static uint8_t peaks[13];
static uint32_t changed[13];
static uint32_t lastFrame;
static bool lit;

// Two nonnegative integers, one four-bit height per column, bass first.
// provide_safe runs this callback on the loop thread.
bool eqSpectrum(int left, int right) {
  const uint32_t now = millis();
  lit = false;
  for (int x = 0; x < 13; ++x) {
    const int level = ((x < 7 ? left : right) >> (4 * (x % 7))) & 15;
    if (level >= peaks[x]) {
      peaks[x] = level;
      changed[x] = now;
    } else if (now - changed[x] >= 170) {
      --peaks[x];
      changed[x] = now - 100;
    }
    for (int y = 0; y < 8; ++y) {
      const int row = 8 - y;
      const uint8_t value = row == peaks[x] ? 7 : row <= level ? 4 : 0;
      pixels[13 * y + x] = value;
      lit |= value != 0;
    }
  }
  matrix.draw(pixels);
  lastFrame = now;
  return true;
}

void setup() {
  matrix.begin();
  matrix.setGrayscaleBits(3);
  matrix.draw(pixels);
  Bridge.begin();
  while (!Bridge.provide_safe("eq_spectrum", eqSpectrum)) delay(1000);
}

void loop() {
  // A pause, lost connection or stopped Linux service must never freeze a frame.
  if (lit && millis() - lastFrame > 650) {
    memset(pixels, 0, sizeof(pixels));
    memset(peaks, 0, sizeof(peaks));
    matrix.draw(pixels);
    lit = false;
  }
  delay(3);
}

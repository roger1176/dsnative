# Avisos de terceiros

Descritores HID e USB Audio em `dsnative/hid_descriptor.py` e `dsnative/audio_descriptor.py` derivados a partir de [DualSense Companion · 6840578](https://github.com/vingt-2/dualsense-companion/blob/6840578dcd6e69eff7c678e4cbce12249cb9e777/dualsense_usb.py).

MIT License

Copyright (c) 2026 vingt-2

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## Prévia 3D do DualSense

- **PS5 Controller**, de [Taohid Animation](https://sketchfab.com/taohidanimation), sob [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Modelo original](https://sketchfab.com/3d-models/ps5-controller-b7bb9c5102a04cb0b1966c6d02bad7d6).
- A [versão utilizada](https://github.com/Kollynce/dualsense-controller/tree/bf606f192bd2ba0ff6462b8939c5a304cb2ede94/controller) separou a geometria original em partes nomeadas e preservou as texturas. O DSNative codifica esse GLB em JavaScript para uso offline e altera luz e materiais em tempo de execução.
- O [mockup alternativo do instalador](scripts/installer-concept/index.html) usa uma renderização frontal desse mesmo modelo.
- O visualizador inclui **Three.js 0.180.0**, sob licença MIT, reunido com GLTFLoader e RoomEnvironment para uso offline. [Licença incluída](dsnative/preview/vendor/THREE-LICENSE.txt), [código de origem](https://github.com/mrdoob/three.js/tree/r180).

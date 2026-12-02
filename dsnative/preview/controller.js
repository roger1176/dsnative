"use strict";

window.DSNativeControllerPreview = class {
  constructor(model, turnButton, status) {
    this.model = model;
    this.canvas = model.querySelector("canvas");
    this.fallback = model.querySelector("[data-model-fallback]");
    this.button = turnButton;
    this.status = status;
    this.reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    this.rotation = -.28;
    this.back = false;
    this.frame = null;
    this.loading = false;
    this.requested = [null, 0];
    this.lights = [];
    this.playerLights = [];
    this.button.addEventListener("click", () => this.turn());
  }

  show(color, pulses, player = false) {
    this.requested = [color, pulses, player];
    if (!this.group) {
      if (!this.loading) {
        this.loading = true;
        this.load().catch(error => {
          this.renderer?.dispose();
          this.environment?.dispose();
          this.group = null;
          this.canvas.hidden = true;
          this.fallback.hidden = false;
          this.button.disabled = true;
          this.status.hidden = false;
          this.status.textContent = "Visualização 3D indisponível neste navegador.";
          console.warn("DSNative 3D", error);
        });
      }
      return;
    }
    if (pulses) this.setBack(false);
    this.animate(color, pulses, player);
  }

  async load() {
    const THREE = window.DSNative3D;
    const renderer = new THREE.WebGLRenderer({ canvas: this.canvas, alpha: true, antialias: true });
    this.renderer = renderer;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.04;

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(33, 1.5, .1, 40);
    this.camera.position.set(0, 0, 7.7);
    this.scene.add(new THREE.HemisphereLight(0xf2f6ff, 0x8b9ec2, 1.35));
    for (const [color, intensity, position] of [
      [0xfff5e7, 2.25, [-4, 5, 6]], [0xc8dcff, 1.1, [5, 2, 4]], [0xadcaff, 1.7, [2, 4, -6]],
    ]) {
      const light = new THREE.DirectionalLight(color, intensity);
      light.position.set(...position);
      this.scene.add(light);
    }
    const room = new THREE.RoomEnvironment();
    const pmrem = new THREE.PMREMGenerator(renderer);
    this.environment = pmrem.fromScene(room, .035);
    this.scene.environment = this.environment.texture;
    this.scene.environmentIntensity = .64;
    room.dispose();
    pmrem.dispose();

    const bytes = atob(window.DSNativeDualSenseGLB);
    const buffer = new Uint8Array(bytes.length);
    for (let i = 0; i < bytes.length; i += 1) buffer[i] = bytes.charCodeAt(i);
    const asset = (await new THREE.GLTFLoader().parseAsync(buffer.buffer, "")).scene;
    this.prepareMaterials(asset);
    const bounds = new THREE.Box3().setFromObject(asset);
    asset.position.sub(bounds.getCenter(new THREE.Vector3()));
    this.group = new THREE.Group();
    this.group.scale.setScalar(4.15 / bounds.getSize(new THREE.Vector3()).x);
    this.group.add(asset);
    this.scene.add(this.group);

    this.canvas.hidden = false;
    this.fallback.hidden = true;
    this.button.disabled = false;
    this.status.hidden = true;
    const observer = new ResizeObserver(() => this.resize());
    observer.observe(this.model);
    this.resize();
    this.show(...this.requested);
  }

  prepareMaterials(asset) {
    asset.traverse(object => {
      if (!object.isMesh) return;
      for (const material of [object.material].flat()) {
        if (object.name.startsWith("lights__touchpad-surround")) {
          material.toneMapped = false;
          this.lights.push(material);
        }
        if (object.name.startsWith("lights__player-indicator")) {
          material.toneMapped = false;
          this.playerLights.push(material);
        }
        if (["VRayMtl55", "front_body", "VRayMtl33", "front_body.001", "front_body.002"].includes(material.name)) {
          material.metalness = .025;
          material.roughness = .52;
        }
      }
    });
    this.lights = [...new Set(this.lights)];
  }

  resize() {
    const width = this.model.clientWidth;
    const height = this.model.clientHeight;
    if (!width || !height) return;
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.render(this.scene, this.camera);
  }

  setBack(back) {
    this.back = back;
    this.button.textContent = back ? "Ver frente" : "Ver verso";
  }

  turn() {
    if (!this.group) return;
    this.setBack(!this.back);
    this.animate(this.requested[0], 0, this.requested[2]);
  }

  animate(color, pulses, player = false) {
    if (this.frame !== null) cancelAnimationFrame(this.frame);
    const target = this.back ? Math.PI + .22 : pulses ? .48 : -.28;
    if (this.reduced.matches) {
      this.rotation = this.back ? Math.PI : 0;
      this.draw(color, 1, player);
      this.frame = null;
      return;
    }

    const initial = this.rotation;
    const started = performance.now();
    const duration = player && pulses ? 650 * pulses : pulses === 2 ? 1200 : 700;
    const step = time => {
      const progress = Math.min(1, (time - started) / duration);
      this.rotation = initial + (target - initial) * (1 - (1 - progress) ** 3);
      const light = pulses ? .22 + .78 * Math.sin(Math.PI * progress * pulses) ** 4 : 1;
      this.draw(color, light, player);
      this.frame = progress < 1 ? requestAnimationFrame(step) : null;
    };
    this.frame = requestAnimationFrame(step);
  }

  draw(color, light, player) {
    this.group.rotation.set(.1, this.rotation, -.035);
    for (const [materials, activeColor] of [[this.lights, player ? null : color], [this.playerLights, player ? color : null]]) {
      for (const material of materials) {
        material.color.set(activeColor || "#181c26").multiplyScalar(activeColor ? .44 : 1);
        material.emissive.set(activeColor || "#000000");
        material.emissiveIntensity = activeColor ? light * 1.65 : 0;
      }
    }
    this.renderer.render(this.scene, this.camera);
  }
};

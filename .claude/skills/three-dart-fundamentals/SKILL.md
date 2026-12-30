---
name: three-dart-fundamentals
description: three_dart scene setup, WebGL renderer in Flutter, Scene, PerspectiveCamera, WebGLRenderer, Object3D hierarchy, animation loop. Use when setting up 3D scenes in Flutter with three_dart, creating cameras, configuring renderers, or managing 3D object transforms in a Flutter app.
metadata:
  triggers: three_dart, Flutter 3D scene, three_dart renderer, PerspectiveCamera Flutter, Object3D Flutter
disable-model-invocation: true
---

# three_dart Fundamentals

> **UNSUPPORTED / UNQUALIFIED — historical reference only.**
>
> **STOP: unmaintained package.** `three_dart` 0.0.16 (2022-11) and `flutter_gl` 0.0.21 (2022-10) have had no release since 2022, and the snippets here are unverified on current Flutter. Tell the user and get their decision before adding either. Maintained candidates to evaluate: `flutter_scene`, `three_js`.

## Iron Law

**Always call renderer.dispose() in the widget dispose() method — failing to do so leaks the WebGL context, causing a crash after ~8 widget recreations on mobile.**

Flutter uses the `three_dart` package — a Dart port of Three.js. API concepts are identical
to Three.js; only syntax changes (Dart instead of JavaScript).

## Widget integration

There is no `ThreeDartWidget` in `three_dart` or `three_dart_jsm`: the host widget drives a `flutter_gl` texture and its own frame loop. Take it from the example of the package version the user approves; do not write it from memory.

## Core Classes

### Scene
```dart
final scene = THREE.Scene();
scene.background = THREE.Color(0x222222);
scene.fog = THREE.Fog(0x222222, 10, 100);
```

### PerspectiveCamera
```dart
// PerspectiveCamera(fov, aspect, near, far)
final camera = THREE.PerspectiveCamera(75, width / height, 0.1, 1000);
camera.position.set(0, 2, 5);
camera.lookAt(THREE.Vector3(0, 0, 0));
```

### WebGLRenderer
```dart
// Configure the renderer once, after the host widget creates it
void configureRenderer(THREE.WebGLRenderer r) {
  renderer = r;
  renderer.setPixelRatio(window.devicePixelRatio);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
}
```

## Object3D Hierarchy

```dart
final group = THREE.Group();
group.add(mesh1);
group.add(mesh2);
scene.add(group);

// Transforms
mesh.position.set(1, 2, 3);
mesh.rotation.y = math.pi / 4;
mesh.scale.setScalar(2.0);
```

## Key Difference from JS Three.js

| JavaScript Three.js | Dart three_dart |
|---------------------|-----------------|
| `new THREE.Scene()` | `THREE.Scene()` |
| `material.color.set(0xff0000)` | `material.color = THREE.Color(0xff0000)` |
| `import * as THREE from 'three'` | `import 'package:three_dart/three_dart.dart' as THREE` |
| `requestAnimationFrame` loop | host widget frame loop (for example a `Ticker`) |
| `window.innerWidth` | Flutter widget `constraints.maxWidth` |

## See Also

- `three-dart-geometry` — geometry types and custom meshes
- `three-dart-materials` — PBR and standard materials
- `three-dart-animation` — AnimationMixer, keyframe clips
- `three-dart-loaders` — GLTF/GLB model loading

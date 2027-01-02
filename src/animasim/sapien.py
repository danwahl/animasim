"""SAPIEN helpers for the URDF models (``get_urdf``) and the animated skins.

SAPIEN draws a material's texture in place of its base colour, not multiplied by it, so a URDF
can carry the coat colour or the fur texture but not both. ``fur`` restores the texture after
loading, tinted per material as the MJCF draws it::

    loader = scene.create_urdf_loader()
    loader.fix_root_link = False
    _, (builder,), _ = loader.parse(str(get_urdf("deer")))
    deer = builder.build(name="deer")
    fur(deer, "deer")

``Animation`` adds the animal's skinned mesh to a scene, with its fur, and poses it through a
clip each step; it is a visual alone, which a rigid body of the animal's hull can carry::

    rat = Animation(scene, "rat")
    scene.update_render()                       # the mesh is on the GPU from the first render
    rat.show(rat.pose("Walk", t), sapien.Pose([x, y, z]))

``contacts`` and ``state`` read a body's contacts and motion for ``animasim.injury.Scorer``.

Needs SAPIEN, and OpenCV, which SAPIEN installs; ``Animation`` also needs a CUDA GPU and torch.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import numpy as np

from . import injury
from .assets import get_mjcf
from .clips import Clips


def _texture(grey: np.ndarray, rgba: str):
    """The greyscale fur texture times a material's colour (the coat's over the texture's mean)."""
    import sapien

    tint = np.array(rgba.split(), np.float32)[:3]
    out = np.empty((*grey.shape, 4), np.uint8)
    out[..., :3] = np.minimum(grey[..., None] / 255 * tint, 1.0) * 255 + 0.5
    out[..., 3] = 255
    # Linear, as SAPIEN reads the URDF's colour: each coat keeps its colour on average.
    return sapien.render.RenderTexture2D(
        out, "R8G8B8A8Unorm", mipmap_levels=int(np.log2(grey.shape[0])) + 1, srgb=False
    )


class _Textures:
    """An MJCF's materials, with each furred one's texture made once, at ``size`` pixels."""

    def __init__(self, mjcf, size: int | None):
        root = ET.parse(mjcf).getroot()
        self.files = {t.get("name"): mjcf.parent / t.get("file") for t in root.iter("texture")}
        self.materials = {m.get("name"): m for m in root.iter("material")}
        self.size, self._greys, self._made = size, {}, {}

    def __call__(self, material: str):
        """The material's fur texture, or None if it has none."""
        m = self.materials[material]
        name = m.get("texture")
        if name is None:
            return None
        if material not in self._made:
            if name not in self._greys:
                import cv2

                grey = cv2.imread(str(self.files[name]), cv2.IMREAD_GRAYSCALE)
                if self.size is not None and grey.shape != (self.size, self.size):
                    grey = cv2.resize(grey, (self.size, self.size), interpolation=cv2.INTER_AREA)
                self._greys[name] = grey
            self._made[material] = _texture(self._greys[name], m.get("rgba"))
        return self._made[material]


def fur(entity, animal: str, size: int | None = 1024) -> None:
    """Give a loaded URDF animal's furred materials their fur: the MJCF material's colour (the
    coat's over the texture's mean) times the greyscale fur texture, as MuJoCo draws it, one
    tinted copy per material. ``size`` is its side in pixels; ``None`` keeps the texture's own, up
    to 4096, at about 85 MB of GPU memory per material, against 5 MB at 1024."""
    import sapien

    mjcf = get_mjcf(animal)
    textures = _Textures(mjcf, size)
    geoms = ET.parse(mjcf).getroot().findall(".//geom[@class='visual']")  # the URDF's visuals
    shapes = entity.find_component_by_type(sapien.render.RenderBodyComponent).render_shapes
    for shape, geom in zip(shapes, geoms, strict=True):
        texture = textures(geom.get("material"))
        if texture is not None:
            for part in shape.parts:
                part.material.base_color_texture = texture


def _matrices(q: np.ndarray) -> np.ndarray:
    """Rotation matrices of unit quaternions (..., 4), (w, x, y, z)."""
    w, x, y, z = np.moveaxis(q, -1, 0)
    return np.stack(
        [
            np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], -1),
            np.stack([2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], -1),
            np.stack([2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], -1),
        ],
        -2,
    )


def _floats(text: str) -> np.ndarray:
    return np.array(text.split(), float)


def _skins(mjcf, bodies: list[str]) -> list[dict]:
    """Each <skin> of an animated MJCF, for skinning to poses of ``bodies``."""
    index = {b: i for i, b in enumerate(bodies)}
    out = []
    for s in ET.parse(mjcf).getroot().iter("skin"):
        rest = _floats(s.get("vertex")).reshape(-1, 3)
        bones = s.findall("bone")
        weights = np.zeros((len(rest), len(bones)))
        for k, b in enumerate(bones):
            weights[_floats(b.get("vertid")).astype(int), k] = _floats(b.get("vertweight"))
        bind = _matrices(np.array([_floats(b.get("bindquat")) for b in bones]))
        out.append(
            {
                "rest": rest,
                "faces": _floats(s.get("face")).astype(np.uint32).reshape(-1, 3),
                "weights": weights,
                "bones": [index[b.get("body")] for b in bones],
                "unbind": bind.transpose(0, 2, 1),
                "bindpos": np.array([_floats(b.get("bindpos")) for b in bones]),
            }
        )
    return out


def _skin(skin: dict, bones: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """A skin's vertices and normals for bone poses, by linear blend skinning as MuJoCo
    skins: each bone takes its vertices from its bind pose to its pose now."""
    p = bones[skin["bones"]]
    rot = _matrices(p[:, 3:]) @ skin["unbind"]  # each bone, from its bind pose to now
    shift = p[:, :3] - np.einsum("bij,bj->bi", rot, skin["bindpos"])
    w = skin["weights"]
    v = np.einsum("vb,bij,vj->vi", w, rot, skin["rest"]) + w @ shift
    f = skin["faces"]
    n = np.zeros_like(v)
    face = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    for k in range(3):
        np.add.at(n, f[:, k], face)
    return v, n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


class Animation(Clips):
    """The animal's skinned mesh in ``scene`` (a ``sapien.Scene``; in ManiSkill, a sub-scene),
    as an entity holding one textured mesh per skin of its animated MJCF, and its clips.

    ``show`` skins the mesh to bone poses (from ``pose``, or ``clips.blend`` of two) by linear
    blend skinning, as MuJoCo skins the MJCF, and writes the vertices and their normals into
    the meshes' GPU buffers. The mesh has no collider."""

    def __init__(self, scene, animal: str, size: int | None = 1024):
        import sapien

        super().__init__(animal)
        mjcf = get_mjcf(animal, skinned=True)
        textures = _Textures(mjcf, size)
        self._skins, shapes = _skins(mjcf, self.bodies), []
        for s, skin in zip(ET.parse(mjcf).getroot().iter("skin"), self._skins, strict=True):
            uv = _floats(s.get("texcoord")).reshape(-1, 2) if s.get("texcoord") else None
            material = sapien.render.RenderMaterial(
                base_color=_floats(textures.materials[s.get("material")].get("rgba"))
            )
            texture = textures(s.get("material"))
            if texture is not None:
                material.base_color_texture = texture
            v, n = _skin(skin, self.pose(self.clips[0], 0.0))
            shapes.append(
                sapien.render.RenderShapeTriangleMesh(
                    v.astype(np.float32),
                    skin["faces"],
                    n.astype(np.float32),
                    np.zeros((len(v), 2), np.float32) if uv is None else uv.astype(np.float32),
                    material,
                )
            )
        body = sapien.render.RenderBodyComponent()
        for shape in shapes:
            body.attach(shape)
        self.entity = sapien.Entity()
        self.entity.name = f"{animal}_skin"
        self.entity.add_component(body)
        scene.add_entity(self.entity)
        self._parts = [shape.parts[0] for shape in shapes]

    def skin(self, bones: np.ndarray) -> list[np.ndarray]:
        """Each skin's vertices for bone poses (``pose``), in the animal's frame."""
        return [_skin(s, bones)[0] for s in self._skins]

    def show(self, bones: np.ndarray, pose=None) -> None:
        """Skin the mesh to bone poses (``pose``) and, if given, put the animal at pose (a
        ``sapien.Pose``). The scene must have rendered once since the animal was added."""
        import torch

        for skin, part in zip(self._skins, self._parts, strict=True):
            v, n = _skin(skin, bones)
            buf = part.cuda_vertices.torch()  # per vertex: position, normal, uv, ...
            buf[: len(v), :6] = torch.from_numpy(np.hstack([v, n])).to(buf)
        torch.cuda.synchronize()
        if pose is not None:
            self.entity.set_pose(pose)


def state(body) -> injury.Body:
    """A rigid body's (``PhysxRigidBodyComponent``) centre of mass and its velocity and angular
    velocity (world)."""
    com = (body.entity_pose * body.cmass_local_pose).p
    return injury.Body(
        np.array(com, float),
        np.array(body.linear_velocity, float),
        np.array(body.angular_velocity, float),
    )


def contacts(scene, body) -> list[injury.Contact]:
    """The last step's contacts on a rigid body, each point with the impulse on it. SAPIEN's
    impulse acts on ``bodies[0]``. A body is its entity's name (SAPIEN's ground is
    ``"ground"``), or ``body<id>`` if unnamed."""
    out = []
    for contact in scene.get_contacts():
        a, b = contact.bodies
        if body not in (a, b) or a is b:
            continue
        other = b if a is body else a
        sign = 1.0 if a is body else -1.0
        name = other.entity.name or f"body{other.entity.per_scene_id}"
        for p in contact.points:
            at, n, j = (np.array(v, float) for v in (p.position, p.normal, p.impulse))
            out.append(injury.Contact(name, at, n, sign * j))
    return out

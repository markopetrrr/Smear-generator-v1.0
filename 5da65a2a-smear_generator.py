bl_info = {
    "name": "Smear Generator",
    "author": "Claude",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "location": "3D Viewport > N Panel > Smear",
    "description": "Generates a Smear plane driven by a simulation-zone geometry nodes setup",
    "category": "Object",
}

import bpy


def add_node(tree, node_type, x, y, **settings):
    node = tree.nodes.new(node_type)
    node.location = (x, -y)
    for key, value in settings.items():
        setattr(node, key, value)
    return node


def vector_math(tree, operation, x, y):
    return add_node(tree, "ShaderNodeVectorMath", x, y, operation=operation)


def math_node(tree, operation, x, y, clamp=False):
    return add_node(tree, "ShaderNodeMath", x, y, operation=operation, use_clamp=clamp)


def compare(tree, operation, x, y):
    return add_node(tree, "FunctionNodeCompare", x, y, data_type='FLOAT', operation=operation)


def read_attribute(tree, name, data_type, x, y):
    node = add_node(tree, "GeometryNodeInputNamedAttribute", x, y, data_type=data_type)
    node.inputs["Name"].default_value = name
    return node


def write_attribute(tree, name, data_type, x, y):
    node = add_node(tree, "GeometryNodeStoreNamedAttribute", x, y, data_type=data_type, domain='POINT')
    node.inputs["Name"].default_value = name
    return node


def delete_points(tree, x, y):
    return add_node(tree, "GeometryNodeDeleteGeometry", x, y, domain='POINT', mode='ALL')


def active_input(node, name):
    """Some nodes have several inputs with the same name, so pick the enabled one."""
    for socket in node.inputs:
        if socket.name == name and socket.enabled:
            return socket
    return node.inputs[name]


def add_sockets(tree):
    interface = tree.interface
    interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')

    settings = (
        ("Drag", 1.0),
        ("Zfighting", 0.12),
        ("Lifetime", 0.5),
        ("Spawn Speed", 0.05),
        ("Stretch", 2.0),
    )
    for name, default in settings:
        socket = interface.new_socket(name, in_out='INPUT', socket_type='NodeSocketFloat')
        socket.default_value = default

    for _ in range(2):
        interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')


def follow_target(tree, obj_info, sim_in, sim_out):
    """Remember where each point was, then move it to where the target is now."""
    link = tree.links.new

    current_position = add_node(tree, "GeometryNodeInputPosition", 205, 465)
    store_previous = write_attribute(tree, "prev-position", 'FLOAT_VECTOR', 295, 415)
    move_to_target = add_node(tree, "GeometryNodeSetPosition", 395, 450)

    sample = add_node(tree, "GeometryNodeSampleIndex", 248, 525,
                      data_type='FLOAT_VECTOR', domain='POINT', clamp=False)
    target_position = add_node(tree, "GeometryNodeInputPosition", 152, 607)
    index = add_node(tree, "GeometryNodeInputIndex", 152, 638)

    link(obj_info.outputs["Geometry"], sim_in.inputs["Geometry"])
    link(obj_info.outputs["Geometry"], sample.inputs["Geometry"])
    link(target_position.outputs["Position"], sample.inputs["Value"])
    link(index.outputs["Index"], sample.inputs["Index"])

    link(sim_in.outputs["Geometry"], store_previous.inputs["Geometry"])
    link(current_position.outputs["Position"], store_previous.inputs["Value"])
    link(store_previous.outputs["Geometry"], move_to_target.inputs["Geometry"])
    link(sample.outputs[0], move_to_target.inputs["Position"])
    link(move_to_target.outputs["Geometry"], sim_out.inputs["Geometry"])

    return move_to_target


def smear_surface(tree, sim_out, group_in):
    """Drag the trailing side of the mesh back along its motion, broken up with noise."""
    link = tree.links.new

    previous = read_attribute(tree, "prev-position", 'FLOAT_VECTOR', 307, 198)
    position = add_node(tree, "GeometryNodeInputPosition", 305, 264)
    motion = vector_math(tree, 'SUBTRACT', 441, 208)
    direction = vector_math(tree, 'NORMALIZE', 546, 227)
    normal = add_node(tree, "GeometryNodeInputNormal", 537, 318)
    facing = vector_math(tree, 'DOT_PRODUCT', 648, 234)
    is_trailing = compare(tree, 'GREATER_THAN', 748, 237)
    trailing_motion = vector_math(tree, 'SCALE', 748, 164)

    speed = vector_math(tree, 'LENGTH', 659, 401)
    is_still = compare(tree, 'LESS_THAN', 751, 383)
    is_still.inputs[1].default_value = 0.001

    noise = add_node(tree, "ShaderNodeTexNoise", 840, 221,
                     noise_dimensions='3D', noise_type='FBM', normalize=True)
    noise.inputs["Scale"].default_value = 5.0
    noise.inputs["Detail"].default_value = 2.0
    noise.inputs["Roughness"].default_value = 0.5
    noise.inputs["Lacunarity"].default_value = 2.0
    noise.inputs["Distortion"].default_value = 0.0

    sharpen = math_node(tree, 'POWER', 958, 201)
    sharpen.inputs[1].default_value = 5.0

    noisy_motion = vector_math(tree, 'SCALE', 1067, 156)
    dragged_motion = vector_math(tree, 'SCALE', 1201, 146)

    remove_still = delete_points(tree, 863, 448)
    drag_offset = add_node(tree, "GeometryNodeSetPosition", 1155, 470)
    lift_offset = add_node(tree, "GeometryNodeSetPosition", 1371, 474)

    lift_normal = add_node(tree, "GeometryNodeInputNormal", 1197, 570)
    lift_amount = vector_math(tree, 'SCALE', 1263, 585)
    lift_amount.inputs[3].default_value = 0.001

    link(previous.outputs["Attribute"], motion.inputs[0])
    link(position.outputs["Position"], motion.inputs[1])
    link(motion.outputs[0], direction.inputs[0])
    link(motion.outputs[0], speed.inputs[0])
    link(motion.outputs[0], trailing_motion.inputs[0])

    link(direction.outputs[0], facing.inputs[0])
    link(normal.outputs["Normal"], facing.inputs[1])
    link(facing.outputs[1], is_trailing.inputs[0])
    link(group_in.outputs["Zfighting"], is_trailing.inputs[1])
    link(is_trailing.outputs[0], trailing_motion.inputs[3])

    link(speed.outputs[1], is_still.inputs[0])
    link(is_still.outputs[0], remove_still.inputs["Selection"])

    link(noise.outputs["Fac"], sharpen.inputs[0])
    link(sharpen.outputs[0], noisy_motion.inputs[3])
    link(trailing_motion.outputs[0], noisy_motion.inputs[0])
    link(noisy_motion.outputs[0], dragged_motion.inputs[0])
    link(group_in.outputs["Drag"], dragged_motion.inputs[3])
    link(dragged_motion.outputs[0], drag_offset.inputs["Offset"])

    link(sim_out.outputs["Geometry"], remove_still.inputs["Geometry"])
    link(remove_still.outputs["Geometry"], drag_offset.inputs["Geometry"])
    link(drag_offset.outputs["Geometry"], lift_offset.inputs["Geometry"])
    link(lift_normal.outputs["Normal"], lift_amount.inputs[0])
    link(lift_amount.outputs[0], lift_offset.inputs["Offset"])

    return lift_offset


def update_trails(tree, sim_in, sim_out, moved_mesh, group_in):
    """Age the old duplicates, drop the expired ones and spawn new ones from fast points."""
    link = tree.links.new

    old_age = read_attribute(tree, "age", 'FLOAT', 150, 720)
    next_age = math_node(tree, 'ADD', 300, 720)
    store_age = write_attribute(tree, "age", 'FLOAT', 450, 720)
    is_expired = compare(tree, 'GREATER_THAN', 450, 880)
    remove_expired = delete_points(tree, 640, 720)

    previous = read_attribute(tree, "prev-position", 'FLOAT_VECTOR', 150, 960)
    position = add_node(tree, "GeometryNodeInputPosition", 150, 1030)
    motion = vector_math(tree, 'SUBTRACT', 300, 960)
    speed = vector_math(tree, 'LENGTH', 450, 960)
    is_slow = compare(tree, 'LESS_THAN', 600, 960)
    remove_slow = delete_points(tree, 760, 960)

    reset_age = write_attribute(tree, "age", 'FLOAT', 920, 960)
    active_input(reset_age, "Value").default_value = 0.0
    store_velocity = write_attribute(tree, "velocity", 'FLOAT_VECTOR', 1080, 960)

    combine = add_node(tree, "GeometryNodeJoinGeometry", 1240, 860)

    link(sim_in.outputs["Trails"], store_age.inputs["Geometry"])
    link(old_age.outputs["Attribute"], next_age.inputs[0])
    link(sim_in.outputs["Delta Time"], next_age.inputs[1])
    link(next_age.outputs[0], active_input(store_age, "Value"))
    link(old_age.outputs["Attribute"], is_expired.inputs[0])
    link(group_in.outputs["Lifetime"], is_expired.inputs[1])
    link(store_age.outputs["Geometry"], remove_expired.inputs["Geometry"])
    link(is_expired.outputs[0], remove_expired.inputs["Selection"])

    link(previous.outputs["Attribute"], motion.inputs[0])
    link(position.outputs["Position"], motion.inputs[1])
    link(motion.outputs[0], speed.inputs[0])
    link(speed.outputs[1], is_slow.inputs[0])
    link(group_in.outputs["Spawn Speed"], is_slow.inputs[1])
    link(moved_mesh.outputs["Geometry"], remove_slow.inputs["Geometry"])
    link(is_slow.outputs[0], remove_slow.inputs["Selection"])
    link(remove_slow.outputs["Geometry"], reset_age.inputs["Geometry"])
    link(reset_age.outputs["Geometry"], store_velocity.inputs["Geometry"])
    link(motion.outputs[0], active_input(store_velocity, "Value"))

    link(remove_expired.outputs["Geometry"], combine.inputs[0])
    link(store_velocity.outputs["Geometry"], combine.inputs[0])
    link(combine.outputs["Geometry"], sim_out.inputs["Trails"])


def stretch_trails(tree, sim_out, group_in):
    """Stretch the duplicates along their velocity, less and less as they age."""
    link = tree.links.new

    velocity = read_attribute(tree, "velocity", 'FLOAT_VECTOR', 640, 1150)
    direction = vector_math(tree, 'NORMALIZE', 800, 1150)
    normal = add_node(tree, "GeometryNodeInputNormal", 800, 1260)
    facing = vector_math(tree, 'DOT_PRODUCT', 960, 1180)
    is_selected = compare(tree, 'GREATER_THAN', 1110, 1180)
    is_selected.inputs[1].default_value = 0.0

    age = read_attribute(tree, "age", 'FLOAT', 640, 1380)
    age_ratio = math_node(tree, 'DIVIDE', 800, 1380, clamp=True)
    fade = math_node(tree, 'SUBTRACT', 950, 1380)
    fade.inputs[0].default_value = 1.0
    amount = math_node(tree, 'MULTIPLY', 1100, 1380)

    offset = vector_math(tree, 'SCALE', 1250, 1300)
    stretch = add_node(tree, "GeometryNodeSetPosition", 1400, 1180)

    link(velocity.outputs["Attribute"], direction.inputs[0])
    link(direction.outputs[0], facing.inputs[0])
    link(normal.outputs["Normal"], facing.inputs[1])
    link(facing.outputs[1], is_selected.inputs[0])

    link(age.outputs["Attribute"], age_ratio.inputs[0])
    link(group_in.outputs["Lifetime"], age_ratio.inputs[1])
    link(age_ratio.outputs[0], fade.inputs[1])
    link(fade.outputs[0], amount.inputs[0])
    link(group_in.outputs["Stretch"], amount.inputs[1])
    link(velocity.outputs["Attribute"], offset.inputs[0])
    link(amount.outputs[0], offset.inputs[3])

    link(sim_out.outputs["Trails"], stretch.inputs["Geometry"])
    link(is_selected.outputs[0], stretch.inputs["Selection"])
    link(offset.outputs[0], stretch.inputs["Offset"])

    return stretch


def build_smear_group(target):
    tree = bpy.data.node_groups.new("Smear", "GeometryNodeTree")
    link = tree.links.new
    add_sockets(tree)

    obj_info = add_node(tree, "GeometryNodeObjectInfo", 0, 460, transform_space='RELATIVE')
    obj_info.inputs["Object"].default_value = target
    obj_info.inputs["As Instance"].default_value = False

    sim_in = add_node(tree, "GeometryNodeSimulationInput", 205, 415)
    sim_out = add_node(tree, "GeometryNodeSimulationOutput", 495, 430)
    sim_in.pair_with_output(sim_out)
    sim_out.state_items.new('GEOMETRY', "Trails")

    group_in = add_node(tree, "NodeGroupInput", 968, 397)
    spare_out = add_node(tree, "NodeGroupOutput", 1103, 398)
    group_out = add_node(tree, "NodeGroupOutput", 1495, 418)
    group_out.is_active_output = True
    spare_out.is_active_output = False

    moved_mesh = follow_target(tree, obj_info, sim_in, sim_out)
    smeared = smear_surface(tree, sim_out, group_in)
    update_trails(tree, sim_in, sim_out, moved_mesh, group_in)
    trails = stretch_trails(tree, sim_out, group_in)

    combine = add_node(tree, "GeometryNodeJoinGeometry", 1560, 480)
    link(smeared.outputs["Geometry"], combine.inputs[0])
    link(trails.outputs["Geometry"], combine.inputs[0])
    link(combine.outputs["Geometry"], group_out.inputs[0])
    link(group_in.outputs["Geometry"], spare_out.inputs[0])

    return tree


class SMEAR_OT_generate(bpy.types.Operator):
    bl_idname = "smear.generate"
    bl_label = "Smear Generate"
    bl_description = "Create a plane with the Smear geometry nodes, using the selected object as the Object Info"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        target = context.active_object
        if target is None:
            self.report({'ERROR'}, "Select an object first")
            return {'CANCELLED'}

        tree = build_smear_group(target)

        bpy.ops.mesh.primitive_plane_add(location=target.location)
        plane = context.active_object
        plane.name = "Smear"

        collections = list(target.users_collection)
        if collections:
            for collection in list(plane.users_collection):
                collection.objects.unlink(plane)
            for collection in collections:
                collection.objects.link(plane)

        modifier = plane.modifiers.new("Smear", 'NODES')
        modifier.node_group = tree

        self.report({'INFO'}, f"Smear created from '{target.name}'")
        return {'FINISHED'}


class SMEAR_PT_panel(bpy.types.Panel):
    bl_label = "Smear"
    bl_idname = "SMEAR_PT_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Smear"

    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        layout.label(text=f"Target: {obj.name}" if obj else "Select an object")
        layout.operator("smear.generate", icon='MOD_PHYSICS')


classes = (SMEAR_OT_generate, SMEAR_PT_panel)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()

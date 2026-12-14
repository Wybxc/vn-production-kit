# Plan the artwork before drawing

Before commissioning or drawing a new image, ask **what would the viewer miss without it?** A new place, a change of light, a private gesture and the passage of time call for different evidence. Sometimes a held expression and the sound of a door are enough. These examples work with hand-drawn art, generated plates, 3D sets or a mix of sources.

## Find the drawings in the script

Read for changes in what the viewpoint character can see, hear or know. Group the resulting shots by **camera position and visible state**. Several pages of dialogue may share one room. A single sentence about seeing someone through the glass from outside may call for an entirely new angle.

Try placing rough silhouettes and a long line of text over the available backgrounds. This often reveals the expensive problems early. A doorway hidden by a portrait cannot introduce a visitor. A key held below the caption gradient cannot reveal who owns it. Move the staging or the text while everything is still cheap to change.

In a first pass, pair each proposed drawing with the shots that need it. Add what changes between uses. That difference often tells you what to paint separately.

| What the audience needs                                 | Candidate artwork                                                  | What to leave available for later                                                     |
| ------------------------------------------------------- | ------------------------------------------------------------------ | ------------------------------------------------------------------------------------- |
| A place they will return to                             | An empty background, also called a plate                           | Clear space for actors, the doorway, a recognizable landmark and the widest crop      |
| A change from afternoon to night                        | A lighting variant of the same plate                               | Fixed window corners, furniture and horizon. Separate lamp glow if the switch is seen |
| A conversation with many small reactions                | Existing portraits or a rig plus the plate                         | Room for turns and gestures, especially near the frame edges                          |
| A repeated change of clothes                            | Isolated garment art fitted to the character                       | Complete collar and shoulders, overlap under hair and room for the torso to turn      |
| An action whose meaning depends on touch or perspective | A dedicated illustration or a small pose variant                   | The exact overlap of the figures and space for the reaction to register               |
| A letter, timetable or message that will be revised     | Blank paper or a screen surface, with separate typeset content     | Editable text, legible lettering and control of the moment each line appears          |
| A recognizable object that opens or rotates             | A clear design drawing, then separate pieces or simple 3D geometry | A consistent hinge, pivot, attachment point or hidden face across views               |

The choices can change with screen time. A coat seen once in a distant shot might only need a painted silhouette. A garment worn through a long conversation can justify adapting a rig. For a small keepsake, first establish its outline at the scale of its later appearance. Model the mechanism if the viewer needs to follow how the parts detach. A stable silhouette and a familiar click may be enough on its return.

## Order the drawings by dependency

1. **Anchor the place.** Choose an existing plate or paint the view used most often. Pin down camera height, entrances, a few landmarks and the main light. A second room in the same home might repeat the floor finish and fabric colors. An exterior view through a door can echo the bench inside. These shared objects make geography legible.
2. **Resolve the risky image early.** Rough in the hardest contact, unusual angle or crowded composition before making a family of variants. A crude 3D blockout can settle which wrist is nearer or where a reflection lands. If the story only needs a reaction, consider [leaving the gesture off screen](aesthetics.md#decide-what-can-stay-off-screen).
3. **Derive related views.** For a matching return shot, work from the accepted drawing. Redraw the shadows, practical lights and reflections that change with the hour. Keep the architecture registered. A crop changes emphasis. Moving from an aisle to the far side of a table reveals new surfaces and usually merits another view.
4. **Finish the dependent art.** Use the chosen room, outfit and neutral character pose as separate references for an event illustration. The room supplies geometry and reflected light. The pose fixes face proportions and identifying details. The new action determines the composition.

When mixing supplied and newly painted backgrounds, compare a wall, a dark object and a window at the same viewing size. Match the texture across broad areas, softness of edges, density of small details and spread of highlights. A gray-looking plate with convincing brushwork may only need a darker black point and more separation in the midtones. Check it behind the actual portrait before commissioning another painting.

## Give the artist a usable brief

An art brief can describe the job of the image in the edit. For the [seat scene](#the-seat-by-the-window), the background could start with this request.

> From the ferry aisle at seated eye level, paint two empty seats beneath a sloping window. The window seat should be easy to identify even with someone occupying the aisle seat. Keep the cushions visible above the dialogue area. Leave the bag and passengers for separate layers. Use soft scumbled reflections on the glass and a dark seam between the two blue cushions. Keep the window frame in view for the later return to this angle.

The seam makes the empty place readable. The window fixes the angle for the return. Both details have a purpose even before the characters arrive. For a push into a painting, plan for the tightest crop. A 2400 × 1350 master supports a 1.25× push to a 1920 × 1080 crop without enlarging pixels. A sideways move may need extra space beyond the crop.

The [built-in stage](../vnkit/stage.py) fits the art to the output canvas **before** applying its centered zoom. To retain the extra detail, a project script can sample each crop directly from the full-size master, then resize once for delivery. Keep the uncropped, ungraded master available for other angles and color revisions.

## Decide which layers move

A still can carry a long exchange. If only the crop changes, keep the painting intact. For independent motion, ask which pixels will become visible at the extremes of travel. Those pixels determine what needs to be separated or painted in.

**A vehicle passing behind posts.** Keep the original. Extract the vehicle, repair any parts interrupted by posts, and restore the empty track where it stood. Copy the foreground posts to a top layer. Move the vehicle along the track with its wheels on the rail, adjusting scale if it recedes. Restore the posts above it. Without the repaired track, a second vehicle remains parked in the frame. Without the top layer, the moving vehicle passes in front of the posts.

**A moving view through glass.** Trace the inside of the pane in the painting's coordinates. Subtract handles, hair and other objects that cross it. A passing pole belongs behind the glass. A cast shadow on a sleeve would need its own shape and timing. Keep reflections attached to the glass and move nearby scenery faster than the horizon. Apply the camera move to the assembled view so the effect follows the sloping edges of the pane.

A standalone script could use the following NumPy operations. The painting and the pole use linear RGB with straight color channels. Each mask is a floating-point array shaped like the image height and width, with values from 0 to 1. Trace the inner glass edge and retain partial coverage around hair and railings.

```python
def passing_pole(painting, pole_rgb, glass, rail, hair, pole_alpha):
    # Keep the masks in painting coordinates until after the composite.
    visible = glass * (1 - rail) * (1 - hair)
    coverage = (visible * pole_alpha)[..., None]
    return painting * (1 - coverage) + pole_rgb * coverage
```

Move the pole color and alpha together under the fixed mask. Apply reflections afterward. On a flattened painting with reflections already present, a soft reduction in exterior brightness through the same mask may be more convincing than an opaque pole. This approach uses no kit code.

For the [bundled compositor](picture.md#set-up-a-shot), an intact illustration can be the `background`. A static cutout can be a full-canvas `layer`. For several moving elements, one option is to combine them into one `sequence` before compositing. An off-center camera move or parallax between layers may be easier in a dedicated renderer.

## The seat by the window

In [this scene](aesthetics.md#the-seat-by-the-window), clearing a seat is an invitation. The first pass needs a view along the aisle, an empty pair of seats and the passenger. The bag changes position. Its presence and absence are the story.

| View       | Reuse                                                | Draw or prepare only if needed                                                                                               |
| ---------- | ---------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| Arrival    | Aisle plate and seated passenger                     | A bag on the empty seat, including its contact shadow                                                                        |
| Glance     | Tighter crop from the same side and a change of gaze | A pose for looking down if the existing one reads poorly                                                                     |
| Offer      | Return to the exact arrival framing                  | Remove the bag and its shadow together. Show the bag resting on the passenger's lap, with the strap folded differently       |
| Acceptance | Same plate and camera, with the second seat occupied | A second seated pose. A shared illustration earns its place if a new overlap, such as shoulders touching, carries the ending |

If the scene ends with the offer, the final pose can be dropped. If the next scene looks back at the passengers from the pier, a new angle through the glass can express how close they have become. That drawing has a different job from another crop of the aisle.

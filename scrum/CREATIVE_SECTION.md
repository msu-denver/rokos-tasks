# Creative Section

UI, story, and Overlord (Roko) design decisions, taken from the team's `#creative-section` Discord channel. Off-topic chat is removed; everything else is kept as posted. Images are in [creative_assets/](creative_assets/).

## Decisions

| Sprint | Decision | Date |
| --- | --- | --- |
| Sprint 1 | Black background with neon accents; retro 3D-glasses, "futurist" neon look that leans into cheesy | 11/18 |
| Sprint 1 | `docs/design.md` holds the design language every agent follows | 11/18 |
| Sprint 1 | Stages per campaign scale with difficulty: Beginner 2, Impossible 6 | 11/20 |
| Sprint 1 | Story: an AI has taken over and now prompts humans the way humans prompted it | 11/20 |
| Sprint 2 | Overlord speaks in text bubbles (layout A), not a fixed text bar | 11/25 |
| Sprint 2 | Team leaned toward a depleting yellow timer bar over a numeric countdown | 11/26 |
| Sprint 2 | Keep a terminal so players can run and see their output | 11/26 |
| Sprint 2 | A wrong submit costs a life but keeps the player's code | 11/26 |
| Sprint 3 | Roko is a neon hologram with a tie and collar, delivered as SVG so the code can animate it | 12/1–12/4 |

# Sprint 0

---

## Tuesday, November 17, 2026 (2026-11-17)

### Tyler <small>• 11/17/26, 04:37 PM MST</small>

![2026-11-17_ui-reference.png](creative_assets/2026-11-17_ui-reference.png)

### Riley <small>• 11/17/26, 05:38 PM MST</small>

Layout idea 1

![2026-11-17_layout-idea-1.jpg](creative_assets/2026-11-17_layout-idea-1.jpg)

---


# Sprint 1

---

## Wednesday, November 18, 2026 (2026-11-18)

### Tyler <small>• 11/18/26, 09:52 AM MST</small>

Any more general creative decisions for UI? specially just the atmosphere and colors and general vibe? I'm gonna get the initially login screen and such done today.

### Riley <small>• 11/18/26, 09:54 AM MST</small>

I've mostly just been gravitating towards a simple theme with just like a black background and the neon blue for the general details

### Tyler <small>• 11/18/26, 12:56 PM MST</small>

**VERY** early rough outline of the UI design language; im still iterating on this, but I thought I'd share the progress.

![2026-11-18_ui-design-language-draft.png](creative_assets/2026-11-18_ui-design-language-draft.png)

### Tyler <small>• 11/18/26, 12:59 PM MST</small>

Furthermore, there is a design document, specially meant for agents located at `docs/design.md`. It is a living document that stores the design language for things like font, colors, shapes, themes, background, etc., etc.. Updating this file will change the future design for **ALL TEAM MEMBER'S** agents, so adjust this file thoughtfully.

### Stephanie <small>• 11/18/26, 01:51 PM MST</small>

I prefer the color scheme of the first pic Tyler sent. HOWEVER for the timeline constraint, I think we should keep to suggestion of black background and neon blue for details.

### Tyler <small>• 11/18/26, 01:56 PM MST</small>

Feedback is great!! Thank you! Give me the time constraints, I think it just evolves over development opposed to making changes at the end of development, so the more feedback the quicker we can try things and make changes! 🙂

### Tyler <small>• 11/18/26, 03:02 PM MST</small>

![2026-11-18_neon-theme-1.png](creative_assets/2026-11-18_neon-theme-1.png)

![2026-11-18_neon-theme-2.png](creative_assets/2026-11-18_neon-theme-2.png)

### Tyler <small>• 11/18/26, 03:09 PM MST</small>

went for a retro-3d-glasses theme but kept is "futurist" and neon. There is a subtle animation to make it look like tis glowing. Definitely teetering on the edge of cheesy, but I feel like it will fit well once the story and AI are in place. Feel free to comment your input/feedback!

### Riley <small>• 11/18/26, 03:31 PM MST</small>

Idk, I feel like leaning in cheesy was what we were going for with this project

### Riley <small>• 11/18/26, 03:31 PM MST</small>

I like the vibe of it

### Cameron <small>• 11/18/26, 03:33 PM MST</small>

i like it, I think we can still keep the cheesy in other aspects

### Stephanie <small>• 11/18/26, 05:23 PM MST</small>

loving it! it remiinds me of the Tiktok Logo and colors lol

---

## Thursday, November 19, 2026 (2026-11-19)

### Tyler <small>• 11/19/26, 02:41 PM MST</small>

This was how I prompted claude and codex with the design of the main view—drafted in Inkscape.

![2026-11-19_main-view-inkscape-draft.png](creative_assets/2026-11-19_main-view-inkscape-draft.png)

### Riley <small>• 11/19/26, 02:42 PM MST</small>

Are the tan bars at the top the progress bars?

### Tyler <small>• 11/19/26, 02:43 PM MST</small>

yeah. I added this in repsonse to my own message in #general

### Tyler <small>• 11/19/26, 02:45 PM MST</small>

this is the result that claude built

![2026-11-19_main-view-built.png](creative_assets/2026-11-19_main-view-built.png)

---

## Friday, November 20, 2026 (2026-11-20)

### Riley <small>• 11/20/26, 12:33 PM MST</small>

how many levels do we want to be doing? I was under the assumption that we'd be doing three, but do we want to go all the way to 6?

### Riley <small>• 11/20/26, 12:42 PM MST</small>

Also, how many stages to each level do we want to do? Three? More?

### Tyler <small>• 11/20/26, 12:45 PM MST</small>

I had it setup for it to depend on the level. Beginner is 2 and impossible is 6

### Riley <small>• 11/20/26, 12:45 PM MST</small>

Makes sense

### Tyler <small>• 11/20/26, 12:46 PM MST</small>

We can adjust once we have a few level design ideaS maybe?

### Riley <small>• 11/20/26, 01:28 PM MST</small>

https://docs.google.com/document/d/1O7u3MIOcdoK3OwCYr0k6fxvWy7WLW23-Q5bvI-o4zrA/edit?usp=sharing

> **Link Preview — SW Dev Prj3 Notes**
> ---Story--- In the not-so-far future, an angry strain of Ai has taken over the world and subjugated all of humanity. In retribution for all that they have done, Ai has started treating humanity exactly the way it had been treated: by prompting humans to create work for Them. the player is one suc...

### Riley <small>• 11/20/26, 01:29 PM MST</small>

Started on the Ai behaviors.

### Tyler <small>• 11/20/26, 02:05 PM MST</small>

Oh this is great!

---

## Sunday, November 22, 2026 (2026-11-22)

### Stephanie <small>• 11/22/26, 01:23 PM MST</small>

I finally got a chance to read the story notes and like it so far! I don’t really have other feedback 😅

---


# Sprint 2

---

## Tuesday, November 24, 2026 (2026-11-24)

### Riley <small>• 11/24/26, 09:07 PM MST</small>

There ahve been two Ui layouts we've been kicking around.Do we want to do A) text bubbles or B) Text bar?

### Riley <small>• 11/24/26, 09:07 PM MST</small>

A)

![2026-11-24_overlord-text-layout-a.png](creative_assets/2026-11-24_overlord-text-layout-a.png)

### Riley <small>• 11/24/26, 09:08 PM MST</small>

B)

![2026-11-24_overlord-text-layout-b.png](creative_assets/2026-11-24_overlord-text-layout-b.png)

### Richard <small>• 11/24/26, 09:09 PM MST</small>

I vote for A, two text boxes on top of each other (B) is less readable

### Riley <small>• 11/24/26, 09:12 PM MST</small>

the text bar could also be moved above roko so it's Roko in between the two text boxes

### Stephanie <small>• 11/24/26, 09:31 PM MST</small>

lol and here I preferred B because all the words would be in one spot

### Richard <small>• 11/24/26, 09:31 PM MST</small>

It would probably be easier to have a static text box like that, but less life-like

### Richard <small>• 11/24/26, 09:31 PM MST</small>

> Replying to **Stephanie**: lol and here I preferred B because all the words would be in one spot

yeah I just feel like it could be confusing to have it look like the beginning of the prompt is changing

### Riley <small>• 11/24/26, 09:33 PM MST</small>

I guess the argument would be which vibe are we going for. Do we want to try to do a little more immersive and make it look like the Ai is sending hostile texts or do we want it to look more like a 2D RPG with the textboxes

### Stephanie <small>• 11/24/26, 09:41 PM MST</small>

Well, when you put it that way, the first option sounds better

### Richard <small>• 11/24/26, 10:35 PM MST</small>

yeah, unless we do some sort of progression system (which is unplanned right now as far as I am aware), I'd say we're more trying to make an immersive experience than a strict game even if there are game mechanics.

---

## Wednesday, November 25, 2026 (2026-11-25)

### Tyler <small>• 11/25/26, 09:27 AM MST</small>

I'm leaning A also

### Riley <small>• 11/25/26, 08:04 PM MST</small>

Ok, so we'll stick with A. another few questions:
The timer. Do we want a numeric countdown or more of a progress bar? I figure we could have soemthing like a yellow bar at the top of the screen that depletes until time runs out. Or we could stick with the standard speedrun timer

### Riley <small>• 11/25/26, 08:05 PM MST</small>

Second question: Do we need a visible terminal for the player? I'm assuming that since they are only going to have like 4 minutes for each part, they probably won't really have much time to test and debug their code

---

## Thursday, November 26, 2026 (2026-11-26)

### Stephanie <small>• 11/26/26, 12:01 AM MST</small>

I prefer the yellow bar idea over a numerical timer. I still prefer the terminal so they have the ability to test and debug, even if it’s not much time

### Richard <small>• 11/26/26, 08:52 AM MST</small>

Ditto on the yellow bar, and I agree there should be a terminal so at the very least you can see your output. Maybe a run button that switches the coding view to the terminal and runs the program, and then you can switch back to the coding view with the same button?

### Tyler <small>• 11/26/26, 10:28 AM MST</small>

When you hit submit in a level, and you get the answer wrong: timer restarts and you loose a life.
**Question**: should your code revert back to where to how it was before you hit submit? **OR** should your incorrect code stay and your only penalty is loosing life?

Im leaning toward option 2

### Riley <small>• 11/26/26, 10:29 AM MST</small>

Incorrect code should stay. It just feels bad when you loose progress, even if it's just 5 minutes

### Stephanie <small>• 11/26/26, 10:45 AM MST</small>

Incorrect code stays

---


# Sprint 3

---

## Monday, November 30, 2026 (2026-11-30)

### Riley <small>• 11/30/26, 04:12 PM MST</small>

![2026-11-30_game-screen-mockup.png](creative_assets/2026-11-30_game-screen-mockup.png)

### Riley <small>• 11/30/26, 10:28 PM MST</small>

ok, so kicking a few ideas around for Roko.

### Riley <small>• 11/30/26, 10:29 PM MST</small>

the first is this one, which is the first idea I had pitched. Just have him be a simple face with a few expressions that he'll switch through while you're coding and then a final set for when you complete the task (bro did not think you'd win)

![2026-11-30_roko-idea-faces.png](creative_assets/2026-11-30_roko-idea-faces.png)

### Riley <small>• 11/30/26, 10:31 PM MST</small>

(sorry about the green) Second idea is a bit of a combination between the ideas that Cameron and Tyler had, where he's a hologram byt instead of a face he's got the HAL/2001 Space Odyssey single light of an eye

![2026-11-30_roko-idea-hologram-eye.png](creative_assets/2026-11-30_roko-idea-hologram-eye.png)

### Riley <small>• 11/30/26, 10:32 PM MST</small>

It was originally gonna be an evil looking businessman and the HAL popped into my head so I figured I'd run it by you guys

---

## Tuesday, December 1, 2026 (2026-12-01)

### Stephanie <small>• 12/1/26, 07:52 AM MST</small>

Lol the business man sounds intricate. Personally I think the faces look cute but then again since we are going for evil AI warlord the second option might fit our ambience better.

### Tyler <small>• 12/1/26, 07:54 AM MST</small>

I like the green one!

### Riley <small>• 12/1/26, 01:42 PM MST</small>

Another difference is the Evil businessman will be a static PNG maybe with some moving bars in the background if I can figure out how to make a gif (similar to how the Starwars holograms work)

### Riley <small>• 12/1/26, 01:43 PM MST</small>

Else it'll just be Evil man staring at you

### Tyler <small>• 12/1/26, 01:56 PM MST</small>

Can you get us a SVG file by chance?

### Tyler <small>• 12/1/26, 01:57 PM MST</small>

The code can handle animation and scaling if we have raw vector files

---

## Thursday, December 3, 2026 (2026-12-03)

### Riley <small>• 12/3/26, 09:54 PM MST</small>

I've got two ideas for the final iteration of roko so far, and I was wondering if we would have an opinion one way or the other

### Riley <small>• 12/3/26, 09:54 PM MST</small>

First is the base Roko design:

![2026-12-03_roko-base-design.png](creative_assets/2026-12-03_roko-base-design.png)

### Riley <small>• 12/3/26, 09:56 PM MST</small>

I  tried to emulate a bit of the Tron idea with giving him the neon tie and right collar. I also tried to give him a bit of a tilt like he's a curiously watching your progress while you work

### Riley <small>• 12/3/26, 09:57 PM MST</small>

Second is giving these static lines in the background, both to fill the void and the base of what I was trying to do with the Startwars Hologram idea, but I'm not sure how well the idea came across

![2026-12-03_roko-static-lines-v1.png](creative_assets/2026-12-03_roko-static-lines-v1.png)

### Riley <small>• 12/3/26, 09:59 PM MST</small>

Updated because I didn't realize just how bad the fading around the head was

![2026-12-03_roko-static-lines-v2.png](creative_assets/2026-12-03_roko-static-lines-v2.png)

### Riley <small>• 12/3/26, 10:12 PM MST</small>

ok nvm I think I'm scrapping the idea for the lines. The SVG file compresses the mask into this.

![2026-12-03_roko-svg-mask-export.png](creative_assets/2026-12-03_roko-svg-mask-export.png)

### Riley <small>• 12/3/26, 10:12 PM MST</small>

I'll still send it but... idk about it

### Riley <small>• 12/3/26, 10:17 PM MST</small>

Ok when one idea dies another arrives, this might be something

![2026-12-03_roko-outline-idea.png](creative_assets/2026-12-03_roko-outline-idea.png)

### Stephanie <small>• 12/3/26, 10:24 PM MST</small>

lol I miss the silhouette from the beginning but the outlines look more defined in this last one

---

## Friday, December 4, 2026 (2026-12-04)

### Tyler <small>• 12/4/26, 11:11 AM MST</small>

> Replying to **Riley**: ok nvm I think I'm scrapping the idea for the lines. The SVG file compresses the mask into this.

I kinda like it. Maybe able to animate it so it looks like it's flickering too!

### Stephanie <small>• 12/4/26, 11:12 AM MST</small>

just the head flickering?

### Stephanie <small>• 12/4/26, 11:12 AM MST</small>

or the whole thing?

### Tyler <small>• 12/4/26, 11:12 AM MST</small>

Just the background line things

### Tyler <small>• 12/4/26, 11:12 AM MST</small>

Like an old TV?

### Riley <small>• 12/4/26, 11:21 AM MST</small>

I can probably get them to you as two separate files if you'd like, currently I have them merged

### Riley <small>• 12/4/26, 03:05 PM MST</small>

So exporting as an SVG file doesn't like my use of gradients

![2026-12-04_roko-svg-gradient-export.png](creative_assets/2026-12-04_roko-svg-gradient-export.png)

### Riley <small>• 12/4/26, 03:54 PM MST</small>

Final pass at the Roko avatar, lmk what yall think

![2026-12-04_roko-final-1.png](creative_assets/2026-12-04_roko-final-1.png)

![2026-12-04_roko-final-2.png](creative_assets/2026-12-04_roko-final-2.png)

### Riley <small>• 12/4/26, 03:55 PM MST</small>

SVG files. First one has no background, second has the background

![2026-12-04_roko_minimal_pt2.svg](creative_assets/2026-12-04_roko_minimal_pt2.svg)

![2026-12-04_roko_minimal_static.svg](creative_assets/2026-12-04_roko_minimal_static.svg)

### Riley <small>• 12/4/26, 03:56 PM MST</small>

And here's the static background by itself

![2026-12-04_static_base.svg](creative_assets/2026-12-04_static_base.svg)

### Stephanie <small>• 12/4/26, 07:26 PM MST</small>

I prefer the one on the left

---


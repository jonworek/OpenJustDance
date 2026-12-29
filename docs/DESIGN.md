# Design

## Play flow

```
Menu → Song list → Player count → Lobby → Dancer choice → Calibration → Dance → Results
                                    └─ Just watch → Video → Song list
```

The song list pairs each cover with its title and artist and restores the last selection and scrolls it into view. Search is accent-insensitive. Import, edit and delete sit below Play, and the song screen accepts dropped videos. The player-count screen offers one to four players. The lobby uses the existing T-pose claim or manual add to associate each player with a live track.

The dancer picker keeps reference images cropped from the selected song and allows players to share a dancer. The one-dancer path goes straight to calibration. The lobby and calibration prioritize a large camera preview and plain instructions. Each tracked person's outline and skeleton share their player colour once they join. Calibration checks visibility at shoulders, hips, wrists and ankles, then looks for a steady head position before starting the three-second countdown. Lighting is informational in developer mode. The T-pose claim keeps its 0.6-second hold and 0.35-second dropout tolerance.

When raw joints are available, the dancer picker uses the existing candidate scoring to choose a crop with good visibility, sharpness, subject size and separation from other dancers. Crops share the reference dancer colors used in the pose comparison.

## TV stage

- Normal play and Just watch use the same centred 16:9 viewport. Portrait and other video shapes fit inside it with black bars as needed. The title, artist, time, progress and pause control sit below the viewport.
- Player frames occupy the upper-left and upper-right corners in player order, with players 3 and 4 directly below players 1 and 2. The rounded camera image is drawn at 80% opacity. Each player has an opaque score badge in their own colour. The badge keeps the score through an absence and prompts the player to step into view.
- While the game is visible, the camera thread crops the clean capture by claimed track ID. It uses detection boxes scaled back to capture resolution, with the existing smoothing and loss hold. Each crop is fitted to the player frame’s aspect ratio to include the whole dancer and available margins, then reduced to the displayed size before it reaches the UI. Developer play keeps the stacked reference video and annotated camera with technical stats.
- Just watch shows the clean, mirrored camera at its original aspect ratio in the upper-right corner as soon as a fresh image arrives. A camera failure or three seconds without a fresh frame hides it. Watching ends at the song list. In normal play, the camera warning appears between the top frames.
- The pause panel sits above the camera frames. Media and scoring pause together, and resuming resets the video stall timer. One player and sink serve successive songs. A timer polls the sink up to 30 times per second and skips frames with a timestamp already shown. The sink stays attached while each song stops.
- The audio route queries the default device off the UI thread at song start, on resume and every 800 ms while playing or paused. It applies device changes to the existing audio output on the UI thread and mutes it during device loss, preserving volume and leaving playback state and position alone.

Results place the highest score first and share places on ties. Each card shows score, stars, best combo and accuracy. Live and result stars use the same accuracy thresholds at 20%, 40%, 60% and 80%. **See my moves** opens the recorded pose comparison on demand. The reference pane seeks back and reads forward to the requested time, with the followed dancer highlighted.

## Visual and input system

The palette in `ui/theme.py` uses dark violet surfaces, lavender actions and a bright yellow focus outline. The same radius and responsive type scale run through the play flow. Window height sets the base body and title sizes. Player colors identify live and result cards, while reference skeletons use the existing dancer palette. Labels and warnings use the English and Spanish strings in `apps/desktop/i18n.py`.

The Qt navigation layer handles directional focus, confirmation and back across the play flow. Each page supplies an enabled default focus. B and Backspace do nothing on the main menu. Arrow and pad directions repeat after 400 ms, then every 120 ms. `PadActions` applies a 0.5 stick dead zone and emits confirmation, back and start on press edges. The joystick adapter uses pygame-ce's joystick input and SDL device bindings. It samples connected devices while Qt owns the window and audio, and dispatches only to the active game window.

F11 toggles full screen. The saved `fullscreen` preference defaults to off, including for settings files written before it was added.

See also [Usage](USAGE.md), [Architecture](ARCHITECTURE.md) and [Song format](SONG_FORMAT.md).

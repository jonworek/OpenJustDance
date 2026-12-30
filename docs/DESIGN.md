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

- Normal play and Just watch share the same centred 16:9 viewport at the top. Other video shapes fit inside it with black bars as needed. The full-width progress line runs directly below it. A single row holds the title, artist, time, camera warning and the mouse-revealed Pause button.
- The bottom row shows opaque, track-specific camera views with the player’s name, score and rating alongside. The camera worker scales the detection box back to capture resolution, fits the crop to the displayed aspect and downsizes it before handing it to the UI. The score stays visible through an absence. Developer play keeps the stacked technical layout.
- The side glow samples the video at 2.5 Hz, reduces it to a few colour samples and caches the two darkened side strips for repaint. The star meters fill from the bottom. Each target is the running accuracy multiplied by the fraction of the selected dancer’s nonempty reference frames passed. Targets keep their high-water mark, and the first star waits for positive points during play. At the end of a fully tracked zero-point song, the meter takes its final star count from Results without changing the fill.
- Just watch centres the whole clean, mirrored camera view below the video when a fresh picture arrives. Camera failure or three seconds without a fresh picture hides it. Watching ends at the song list.
- The pause panel covers the stage when paused. Media and scoring pause together, and resuming resets the video stall timer. One player and sink serve successive songs. A timer polls the sink up to 30 times per second and skips frames with a timestamp already shown. The sink stays attached while each song stops.
- The main thread holds a media-device monitor and reads the default output once at startup so Qt on Windows can deliver device changes through the main event loop. Later reads run on a worker when the song starts, on resume, on output-change notifications and every 800 ms while playing or paused. The route mutes during device loss and reopens a returning device with the same ID by setting an empty device and then the returned device on the existing audio output, preserving volume, mute, playback state and position.

Results place the highest score first and share places on ties. Each card shows score, stars, best combo and accuracy. Live and result stars use the same accuracy thresholds at 20%, 40%, 60% and 80%. **See my moves** opens the recorded pose comparison on demand. The reference pane seeks back and reads forward to the requested time, with the followed dancer highlighted.

## Visual and input system

The palette in `ui/theme.py` uses dark violet surfaces, lavender actions and a bright yellow focus outline. The same radius and responsive type scale run through the play flow. Window height sets the base body and title sizes. Player colors identify live and result cards, while reference skeletons use the existing dancer palette. Labels and warnings use the English and Spanish strings in `apps/desktop/i18n.py`.

The Qt navigation layer handles directional focus, confirmation and back across the play flow. Each page supplies an enabled default focus. Normal playback has no focused control while Pause is hidden. B and Backspace do nothing on the main menu. Arrow and pad directions repeat after 400 ms, then every 120 ms. `PadActions` applies a 0.5 stick dead zone and emits confirmation, back and start on press edges. The joystick adapter uses pygame-ce's joystick input and SDL device bindings. It samples connected devices while Qt owns the window and audio, and dispatches only to the active game window.

F11 toggles full screen. The saved `fullscreen` preference defaults to off, including for settings files written before it was added.

See also [Usage](USAGE.md), [Architecture](ARCHITECTURE.md) and [Song format](SONG_FORMAT.md).

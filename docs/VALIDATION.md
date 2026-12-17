> Historical evidence: the original RC6 (with the private reference catalog), not the public ZIP. The RC6 GIF also depicts that original build.

# RC6 validation

- Exact installable ZIP SHA-256: `a86a20a451a65c51e52810583cecbbd1d37a8609d7a611f12362590fd0ba3ef3`.
- Automated Blender suites: Windows / Blender 5.2.2 LTS, 16/16; Linux / Blender 4.3.2, 16/16.
- Windows interactive smoke test: panel opened, default cube selected, geometry/style/contact completed in the read-only integrated audit. Modules not applicable or not requested were skipped.
- In the four synthetic static repair cases the original meshes were unchanged. Before/after renders, including GLB reimports, differed at zero of 131,072 compared pixels in the Windows run. The negative control detected 1,931 differing pixels.
- The tests do not establish universal equivalence or GPU performance. They used one camera per static case; the external Khronos validator was not run in that acceptance suite.
- The GIF combines two real screenshots from the Windows check; it is not a performance recording.

## Public edition

The exact public ZIP passed 16/16 automated suites on Linux, Blender 4.3.2.
The anatomy suite verifies custom and built-in mappings without reference data.
The public ZIP was not retested on Windows; the Windows result above applies
only to the original RC6.

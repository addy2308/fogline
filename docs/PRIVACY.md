# Privacy and data handling

FogLine is built so that the safest data is the data we never keep.

| Data | Kept? | How long | Why |
|---|---|---|---|
| Camera frame | **No.** Decoded in memory inside the Lambda, discarded after the estimate | 0 s | The estimate needs pixels; the business does not |
| Rider ID, vehicle ID, phone ID | **No.** The API ignores them even if sent (tested in `test_no_image_or_driver_id_is_persisted`) | n/a | Fog is a property of the road, not of the rider |
| Location of a reading | Rounded to ~1 m, grouped into ~1 km cells for display | 24 h (DynamoDB TTL) | To draw the fog map |
| Visibility, confidence, band | Yes | 24 h | To draw the fog map |
| Hourly forecast per ~5 km cell | Yes | 48 h | Planning |
| Offline queue on the phone | Up to 10 frames, only while offline, deleted after upload | until online | So readings survive dead zones |

**Faces and number plates:** Because frames are never written anywhere, we do not need a blurring step. If a future feature ever stores images (e.g. collecting a training set), it must blur faces and plates first (e.g. with Amazon Rekognition) and be opt-in.

**Encryption:** DynamoDB and the S3 site bucket use server-side encryption. All traffic is HTTPS (CloudFront, API Gateway).

**Least privilege:** each Lambda has only the IAM actions it needs (the estimator can only write to the table; the map can only read; only the speech function can call Polly).

**Bedrock:** the briefing model receives only aggregated numbers (count of cells, worst visibility, km saved), never coordinates of individuals.

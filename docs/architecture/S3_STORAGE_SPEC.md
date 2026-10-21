# Cloud-Native S3 Storage Engine Specification

**Document Version:** 1.0.0  
**Branch:** `feat/s3-storage-engine`  
**Target Course:** GTU DI05016031 — Cloud and Data Center Technology (Sem-5 IT)  
**Author:** Aayush Bankar  

---

## 1. Executive Summary & Objective

In modern cloud data centers, ephemeral services must maintain strict **statelessness** across compute nodes. Storing uploaded files on a local filesystem (`/app/uploads`) prevents horizontal scaling across multiple container replicas and risks data residue on host disks.

This specification defines the migration of **OneTimeShare** from local disk storage to an enterprise-grade, S3-compatible cloud object storage engine (**MinIO / AWS S3**).

---

## 2. Architecture & Object Lifecycle

```
[ Client Upload ]
       |
       v (HTTPS Multipart)
[ OneTimeShare API Gateway ]
       |
       v (Chunked ChaCha20-Poly1305 Encryption)
[ S3 Storage Service Layer ]
       |
       +---> PUT Object (Encrypted Ciphertext) ---> [ MinIO / AWS S3 ]
       |                                             Bucket: onetimeshare-vault
       +---> Register Token & TTL --------------> [ Redis Cache ]
       
[ Consumer Download Link ]
       |
       v (GET /d/:token)
[ OneTimeShare API Gateway ]
       |
       +---> Check Token & Lock ---------------> [ Redis Cache ]
       |
       +---> Stream Ciphertext Chunks <---------- [ MinIO / AWS S3 ]
       |
       v (On-The-Fly Chunked Decryption)
[ Client Response Stream ]
       |
       v (Generator finally: block)
[ Atomic Cleanup ]
       +---> DELETE Object ---------------------> [ MinIO / AWS S3 ]
       +---> Evict Token & Burn ----------------> [ Redis Cache ]
```

---

## 3. Configuration Contract

The S3 engine is configured through environment variables with sensible defaults for local development:

| Variable | Description | Default (Local MinIO) | Production / AWS |
| :--- | :--- | :--- | :--- |
| `STORAGE_BACKEND` | Active storage provider | `local` | `s3` |
| `S3_ENDPOINT_URL` | S3 API endpoint URL | `http://localhost:9000` | `https://s3.amazonaws.com` |
| `S3_ACCESS_KEY` | S3 / MinIO access key ID | `minioadmin` | AWS IAM Access Key ID |
| `S3_SECRET_KEY` | S3 / MinIO secret access key | `minioadmin` | AWS IAM Secret Access Key |
| `S3_BUCKET_NAME` | Target storage bucket | `onetimeshare-vault` | `production-vault-bucket` |
| `S3_REGION` | S3 bucket region | `us-east-1` | AWS region (e.g. `ap-south-1`) |
| `S3_USE_SSL` | Enable TLS/SSL connection | `false` | `true` |

---

## 4. Key Security & Operational Invariants

1. **Zero Plaintext on S3**: Only encrypted ciphertext is pushed to S3. Plaintext files never hit either local disk or S3 buckets.
2. **Streaming IO**: Large files must stream in 64 KB chunks directly to/from S3 without loading the full file into server RAM.
3. **Atomic Purge**: Successful consumption immediately triggers an S3 `DeleteObject` API call and a Redis key purge.
4. **Fallback Native Lifecycle**: If an object is abandoned (never downloaded), MinIO/S3 native bucket lifecycle policies automatically purge expired blobs.
5. **Dual Mode Compatibility**: Setting `STORAGE_BACKEND=local` preserves existing filesystem functionality for air-gapped environments without S3 infrastructure.

---

## 5. Syllabus Practical Mapping

* **Practical 1 (Modular Cloud Architecture)**: Decoupling compute and object storage tiers.
* **Practical 7 (Cloud Object Storage - S3)**: S3 API interactions, bucket lifecycle rules, and object streaming.
* **Practical 9 (MinIO & Secure Access)**: MinIO integration with access key governance and encrypted buckets.
* **Practical 10 (Docker Orchestration)**: Multi-container deployment incorporating MinIO alongside Redis and the application.

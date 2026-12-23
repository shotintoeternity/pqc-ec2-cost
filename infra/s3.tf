# Private results bucket: synthetic results, logs, manifests and the study code archive only.
resource "random_id" "bucket" {
  byte_length = 4
}

resource "aws_s3_bucket" "results" {
  bucket        = "${var.project}-results-${random_id.bucket.hex}"
  force_destroy = false # archive locally, then empty the bucket deliberately before destroying it
}

resource "aws_s3_bucket_public_access_block" "results" {
  bucket                  = aws_s3_bucket.results.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "results" {
  bucket = aws_s3_bucket.results.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "results" {
  bucket = aws_s3_bucket.results.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "results" {
  bucket = aws_s3_bucket.results.id
  rule {
    id     = "expire-cloud-copies"
    status = "Enabled"
    filter {}
    expiration {
      days = var.results_retention_days
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

data "aws_iam_policy_document" "results_tls_only" {
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.results.arn, "${aws_s3_bucket.results.arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "results" {
  bucket     = aws_s3_bucket.results.id
  policy     = data.aws_iam_policy_document.results_tls_only.json
  depends_on = [aws_s3_bucket_public_access_block.results]
}

# Study code (git archive of HEAD), fetched by hosts at boot. Re-uploaded when the archive changes.
resource "aws_s3_object" "code" {
  count  = length(var.hosts) > 0 ? 1 : 0
  bucket = aws_s3_bucket.results.id
  key    = "code/study.tar.gz"
  source = var.code_tarball
  etag   = filemd5(var.code_tarball)
}

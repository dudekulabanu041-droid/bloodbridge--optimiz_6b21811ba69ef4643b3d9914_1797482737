# Future Enhancements

1. **AWS SNS & SES Integration:** Connect `services/notification_service.py` to Amazon SNS (SMS alerts) and Amazon SES (email confirmations) for out-of-band emergency notifications.
2. **Automated Expiry Cleanup Job:** Schedule an AWS Lambda function (triggered by EventBridge) to scan `BloodInventory` batches daily and flag or quarantine expired units automatically.
3. **Blood Compatibility Matching:** Automatically suggest compatible donor/inventory blood groups (e.g., `O-` universal red-cell compatibility) when exact-match stock is low.
4. **Geolocation & Hospital Radius Filtering:** Use Amazon Location Service or city/postal distance sorting to connect emergency requests with the nearest available donors.
5. **Analytics & Exportable Reports:** Add Chart.js visualizations for monthly donation trends and CSV/PDF report exports for hospital audits.
6. **Multi-Branch Blood Bank Support:** Partition inventory by `center_id` so regional blood banks can share stock across hospitals.

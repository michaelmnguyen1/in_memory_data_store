import json
import threading

from datastore.entity import DatastoreTransaction


class DatastoreService:
    def __init__(self):
        self.master_datastore: {str, str} = {}
        self.active_transaction_map: {str, DatastoreTransaction} = {}
        # all_keys_active_transactions and duplicate_key_committed_flag in DatastoreTransaction
        # are used to enforce the requirement for transactions with overlapping keys, where
        # the first transaction commits succeed and all other transactions with the same key
        # fail when they commit. They  provide an alternative solution to the db versioning solution
        # and achieves the same result.
        # Each put and delete adds its transaction to the set of  [DatastoreTransaction]
        # so concurrent transactions are tracked by the overlapping keys.
        # The first transaction commits would succeed because its duplicate_key_committed_flag
        # is false amd set duplicate_key_committed_flag of other
        # transactions to true. Other transactions with the same key would fail because
        # their duplicate_key_committed_flag is true.
        self.all_keys_active_transactions: {str, [DatastoreTransaction]} = {}
        self.curr_transaction_count = 0
        self.lock = threading.Lock()

    def get_new_transaction_id(self, client_address: tuple) -> DatastoreTransaction:
        return client_address[0] + "-" + str(client_address[1])

    def get_existing_transaction_id(self, client_address: tuple) -> DatastoreTransaction:
        transaction_id = client_address[0] + "-" + str(client_address[1])
        datastore_transaction = self.active_transaction_map.get(transaction_id)
        if datastore_transaction is None:
            return None
        else:
            return transaction_id

    def start_transaction(self, transaction_id: str) -> DatastoreTransaction:
        datastore_transaction = self.active_transaction_map.get(transaction_id)
        if datastore_transaction is not None:
            raise Exception("Duplicate transaction start on the same TCP connection")

        self.curr_transaction_count = self.curr_transaction_count + 1
        datastore_transaction = DatastoreTransaction(transaction_id)
        self.active_transaction_map[transaction_id] = datastore_transaction
        return datastore_transaction

    def put(self, transaction_id: str, key: str, value: json):
        if transaction_id is None:
            self.master_datastore[key] = value
            return

        datastore_transaction = self.active_transaction_map.get(transaction_id)
        if datastore_transaction is None:
            raise Exception("Invalid transaction id " + transaction_id)

        try:
            self.lock.acquire()
            datastore_transaction.put(key=key, value=value,
                                      all_keys_active_transactions=self.all_keys_active_transactions)

        finally:
            self.lock.release()

    def delete(self, transaction_id: str, key: str):
        if transaction_id is None:
            self.master_datastore[key] = None
            return

        datastore_transaction = self.active_transaction_map.get(transaction_id)
        if datastore_transaction is None:
            raise Exception("Invalid transaction id " + transaction_id)

        try:
            self.lock.acquire()
            datastore_transaction.delete(self.master_datastore, key=key,
                                         all_keys_active_transactions=self.all_keys_active_transactions)

        finally:
            self.lock.release()

    def get(self, transaction_id: str, key: str):
        if transaction_id is None:
            return self.master_datastore.get(key)

        datastore_transaction = self.active_transaction_map.get(transaction_id)
        if datastore_transaction is None:
            raise Exception("Invalid transaction id " + transaction_id)

        # use datastore_transaction.get instead of using datastore_transaction.transaction_datastore[key]
        # for consistency with other methods in datastore_transaction
        return datastore_transaction.get(self.master_datastore, key=key)

    def commit(self, transaction_id: str):
        datastore_transaction: DatastoreTransaction

        datastore_transaction = self.active_transaction_map.get(transaction_id)
        if datastore_transaction is None:
            raise Exception("Invalid transaction id " + transaction_id)

        try:
            self.lock.acquire()
            datastore_transaction.commit(datadstore=self.master_datastore,
                                         all_keys_active_transactions=self.all_keys_active_transactions)

        finally:
            # use try here just in case there is a run-time error to ensure the lock is released
            try:
                # whether the transaction commits successfully or not, remove it from datastore_transaction_map
                self.active_transaction_map.pop(transaction_id)
                datastore_transaction = None
                self.curr_transaction_count = self.curr_transaction_count - 1

            finally:
                self.lock.release()

    def rollback(self, transaction_id: str):
        try:
            self.lock.acquire()
            if transaction_id not in self.active_transaction_map:
                raise Exception("Invalid transaction id " + transaction_id)

            datastore_transaction = self.active_transaction_map[transaction_id]
            datastore_transaction.rollback(all_keys_active_transactions=self.all_keys_active_transactions)

        finally:
            # use try here just in case there is a run-time error to ensure the lock is released
            try:
                # whether the transaction rollback successfully or not, remove it from datastore_transaction_map
                if transaction_id in self.active_transaction_map:
                    self.active_transaction_map.pop(transaction_id)
                    datastore_transaction = None
                self.curr_transaction_count = self.curr_transaction_count - 1

            finally:
                self.lock.release()

    # this method is used to clean up transaction in case the TCP connection is disconnected.
    # The difference is if the transacton does not exist for the transaction_id,
    # it does not raise an exception
    def cleanup_transaction(self, transaction_id: str):
        try:
            self.lock.acquire()
            if transaction_id not in self.active_transaction_map:
                return

            datastore_transaction = self.active_transaction_map[transaction_id]
            datastore_transaction.rollback(all_keys_active_transactions=self.all_keys_active_transactions)
            self.active_transaction_map.pop(transaction_id)
            datastore_transaction = None

        finally:
            self.lock.release()

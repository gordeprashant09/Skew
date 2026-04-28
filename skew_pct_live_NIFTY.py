#### prepare skew percentiles ####

import pandas as pd
import numpy as np
import os
from sklearn.linear_model import LinearRegression
from pymongo import MongoClient
import datetime
import math 
from pymongo import DESCENDING
import time


class SkewLive:

    def __init__(self,
                 skew_path,
                 mongo_uri,
                 instrument_name
                 ):
        
        self.skew_path = skew_path
        self.mongo_uri = mongo_uri
        self.instrument_name = instrument_name

        self.list_dir = os.listdir(skew_path)
        self.client = MongoClient(mongo_uri)

        self.db = self.client["IV_DATA"]
        self.db_skew = self.client["SKEW_DATA"]  # Database

        self.collections = {
                            "NIFTY": "IV_Collection_NIFTY"
                            }
        
    def percentile_rank_leq(self,arr, x):
        
        a = np.asarray(arr, dtype=float)
        a = a[np.isfinite(a)]
        if a.size == 0:
            raise ValueError("empty/invalid array")
        
        return 100.0 * np.mean(a <= x)
    
    def __prepare__dte__collection__(self):
        
        ### create dte collection here ###
        self.dte_collection = {}

        for file in self.list_dir:
            df = pd.read_csv(os.path.join(self.skew_path,file))
            # print(file.split("_"))
            self.dte_collection[file] = int(file.split("_")[8]), df

    def regression(self,
                df,
                base):
    
        total = len(df)
        if total == 0:
            raise ValueError("Empty df in regression")

        # ---------------- TRAIN: all rows except the last N ----------------
        train = df.copy()
        # X: inputs (sigma, T), y: output (skew)

        X = train[['iv_atm']].to_numpy()
        y = train[base].to_numpy()

        # drop rows with NaNs/Infs
        m = np.isfinite(X).all(axis=1) & np.isfinite(y)
        X, y = X[m], y[m]
        model = LinearRegression().fit(X, y)
        print(rf'r_2 : {model.score(X, y)}')
        X_all = df[['iv_atm']].apply(pd.to_numeric, errors='coerce')

        y_hat = np.full(len(df), np.nan)
        pred_mask = X_all.notna().all(axis=1).to_numpy()

        if pred_mask.any():
            y_hat[pred_mask] = model.predict(X_all.loc[pred_mask].to_numpy())

        # 6) residuals (align with df[base], coerce to numeric for safe subtraction)
        y_full = pd.to_numeric(df[base], errors='coerce').to_numpy()

        residual = y_full - y_hat

        return residual, model
    
    def __dte__today__extractor__(self):

        while True:

            ######### extract today's DTE ##########
            sample_doc = self.db[self.collections[self.instrument_name]].find_one(
                                                                                {"INSTRUMENT": self.instrument_name},
                                                                                projection={"_id": 0, 
                                                                                            "datetime": 1,
                                                                                            "dte": 1},
                                                                                sort=[("datetime", DESCENDING)]
                                                                                )
            if str(pd.to_datetime('today'))[:10] != sample_doc['datetime'][:10]:
                print(f'{self.instrument_name} is not updated for today"s data')
                print(f"trying again")
                time.sleep(2)

                continue
            else:
                self.dte_today = sample_doc['dte']
                break

        ##### filter the dataframes with todays dte ####

        print(self.dte_collection)
        dte_filtered  = [a for a,(b,c) in self.dte_collection.items() if b == self.dte_today]
        dfs_dte_filtered  = [c for a,(b,c) in self.dte_collection.items() if b == self.dte_today]
        print('dte_today')
        print(self.dte_today)
        print(dfs_dte_filtered)

        ### rolling_days = 50 ###
        self.dfs = pd.concat(dfs_dte_filtered[-50:])

    def __train__models__(self):

        self.residual_puts, self.model_puts = self.regression(df = self.dfs,
                                        base = 'put_iv_raw_skew')

        self.residual_calls, self.model_calls = self.regression(df = self.dfs,
                                        base = 'call_iv_raw_skew')
        
        return None
    
    def __run__loop__(self):
        while True:
            now = pd.to_datetime('today')

            if (now.hour >= 16) or ((now.hour == 15) & (now.minute >30)):
                    
                    break
        
            for instrument_name, collection_name in self.collections.items():


                    doc = self.db[collection_name].find_one(
                                                    {"INSTRUMENT": instrument_name},
                                                    
                                                    projection={"_id": 0, "datetime": 1, "IV_ATM": 1,\
                                                                "SYN_FUT": 1, "call_skew_iv": 1,\
                                                                "put_skew_iv": 1},

                                                    sort=[("datetime", DESCENDING)]
                                                    )

                    iv_atm_live = doc['IV_ATM']
                    datetime_latest = doc['datetime']
                    syn_fut_live = doc['SYN_FUT']
                    call_skew_iv_live = doc["call_skew_iv"]
                    put_skew_iv_live = doc["put_skew_iv"]

                    skew_put_hat = self.model_puts.predict([[iv_atm_live]])[0]
                    skew_call_hat = self.model_calls.predict([[iv_atm_live]])[0]

                    skew_put_live = put_skew_iv_live/iv_atm_live - 1
                    skew_call_live = call_skew_iv_live/iv_atm_live - 1

                    resid_put = skew_put_live - skew_put_hat
                    resid_call = skew_call_live - skew_call_hat

                    pct_res_put = self.percentile_rank_leq(self.residual_puts, resid_put)
                    pct_res_call = self.percentile_rank_leq(self.residual_calls, resid_call)

                    collection_name_skew = f"Skew_Collection_{instrument_name}"
                    collection_skew = self.db_skew[collection_name_skew]

                    data = [{
                            "datetime_latest":datetime_latest,
                            "date":datetime_latest[:10],
                            "SYN_FUT" : syn_fut_live,
                            "skew_call_live":skew_call_live,
                            "skew_put_live":skew_put_live,
                            "resid_call":resid_call,
                            "resid_put":resid_put,
                            "pct_res_put" : pct_res_put,
                            "pct_res_call" : pct_res_call,
                            "put_skew_iv_live":put_skew_iv_live,
                            "call_skew_iv_live":call_skew_iv_live,
                            "dte_today" : self.dte_today,
                            "iv_atm_live":iv_atm_live
                            }]
                    
                    result = collection_skew.insert_many(data)

                    print(f"pct_res_put : {pct_res_put}",
                            f"pct_res_call : {pct_res_call}")
            
            time.sleep(30)

def run_my_class(args):

    __sl__ = SkewLive(**args)
    print('running : SkewLive Class')
    print('preparing dte_collection')
    __sl__.__prepare__dte__collection__()

    print('extracting dte using todays value')
    __sl__.__dte__today__extractor__()

    print('training the model')
    __sl__.__train__models__()

    print('running the while loop to fill the percentile values')
    __sl__.__run__loop__()

def main():

    skew_path = '/mnt/Quant_Research/skews/1_moneyness_new'
    mongo_uri = "mongodb://135.0.57.156:27017"
    instrument_name = 'NIFTY'

    args = {
            "skew_path" : skew_path,
            "mongo_uri" : mongo_uri,
            "instrument_name" : instrument_name
            }

    run_my_class(args=args)

if __name__ == "__main__":
    main()
     